"""Judges any driver from outside, by the rulebook and by what really happened. Knows nothing about how it decides."""
from __future__ import annotations

import math
from collections import Counter

from saplan.search import TICK
from saplan.sim import Simulation, pose

from .observe import floor_distance

ROBOT, BODY, BOX, SUB = 0.33, {"walker": 0.25, "forklift": 0.45}, 0.30, 6       # as in tests/test_behaviour.py
PATIENCE = 20.0      # [s] this long without getting closer to the goal is still fine (waiting, going round)


class Judged(Simulation):
    """The simulator, with a book of every rule a started step breaks, given what the robot knew at that moment."""

    def __init__(self, *args, reflex=True, **kw):
        super().__init__(*args, explain=kw.pop("explain", False), **kw)
        self.broken, self.moments, self.pauses, self.reflex = Counter(), [], 0, reflex

    def _paused(self, r):
        why = super()._paused(r) if self.reflex else []
        self.pauses += bool(why)
        return why

    def _account(self, r):
        super()._account(r)
        for s in r.steps[:1]:
            if s.t0 == self.now:
                for kind, rule in self.constraints(r).broken(s):
                    self.broken[f"{kind} {rule}"] += 1
                    self.moments.append((self.now, kind, rule))


def contacts(sim, name="R1"):
    """[(tick, with whom)] touched while moving, against ground truth. One long touch counts once."""
    found, last = [], {}
    for f, g in zip(sim.log, sim.log[1:]):
        r = f["robots"][name]
        for k in range(SUB):
            (x, y, _), (x2, y2, _) = pose(r, f["t"] + k / SUB), pose(r, f["t"] + (k + 1) / SUB)
            if math.dist((x, y), (x2, y2)) < 1e-6:
                continue
            touching = [("thing", b) for b in f["boxes"] if math.dist((x, y), b) <= ROBOT + BOX]
            for who, m in f["movers"].items():
                p = [a + (b - a) * k / SUB for a, b in zip(m["pos"], g["movers"][who]["pos"])]
                if math.dist((x, y), p) <= ROBOT + BODY[m["kind"]]:
                    touching.append(("person", who))
            for t in touching:
                if f["t"] - last.get(t, -99) > 2:
                    found.append((f["t"], *t))
                last[t] = f["t"]
    return found


def no_progress(sim, name="R1"):
    """Seconds without getting closer to the goal than ever before on this job, beyond PATIENCE. Sees standing still
    and driving in circles alike."""
    seconds, job, best, since, far = 0.0, None, math.inf, 0, {}
    for f in sim.log:
        r = f["robots"][name]
        if (r["done"], r["goal"]) != job:
            job, best, since = (r["done"], r["goal"]), math.inf, f["t"]
            far = floor_distance(sim.world, r["goal"]) if r["goal"] else {}
        if r["goal"] and r["cell"] != r["goal"]:
            if far.get(r["cell"], math.inf) < best:
                best, since = far[r["cell"]], f["t"]
            seconds += TICK * ((f["t"] - since) * TICK > PATIENCE)
    return seconds


def standing_where_not_allowed(sim, name="R1"):
    """Seconds spent standing where the rules say `no_stop`. Pausing halfway for somebody who stepped in is not counted."""
    seconds = 0.0
    for f in sim.log:
        r = f["robots"][name]
        s = next((s for s in r["steps"] if s.t0 <= f["t"] < s.t1), None)
        standing = r["goal"] and r["cell"] != r["goal"] and (s is None or s.a == s.b)
        seconds += TICK * bool(standing and not sim.book.may_stop(sim.world, r["cell"], r["heading"]))
    return seconds


def verdict(sim, name="R1") -> dict:
    touched = contacts(sim, name)
    return {"jobs": sim.robots[0].done, "people touched": sum(k == "person" for _, k, _ in touched),
            "things touched": sum(k == "thing" for _, k, _ in touched), "stuck": no_progress(sim, name),
            "no_stop": standing_where_not_allowed(sim, name), "pauses": sim.pauses, "broken": dict(sim.broken)}
