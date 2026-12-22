"""The same random days under both rulebooks, and the moments at which they part.

Two runs drift apart after their first difference, so comparing them tick by tick says nothing about any single
decision. Every decision is therefore judged where it was made: whoever drives, the other rulebook is asked at each
tick what it would do in exactly that situation. Where the answers differ, the world is copied, dice included, and the
other one takes over in the copy. The two half minutes that follow differ only by that one change of mind.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..search import TICK
from ..sim import Simulation, pose
from .drive import Driver
from .measure import ARM, BRISK, Recorder, summary

FUTURE = round(30 / TICK)       # how long both futures are followed
DIFFERENT = 0.5                 # [m] two plans that never lead further apart than this are the same choice
SAME = round(4 / TICK)          # disagreeing again within this time is still the same moment
SAVE = round(10 / TICK)         # a copy of the world is put aside this often, to get back to a moment quickly
SOON = round(10 / TICK)         # what went wrong within this time may have to do with the choice
MOST = 3                        # moments per day and driver whose two futures are driven
SIDES = "today", "proposed"

# how much of each counts as worth mentioning; brings unlike things on one scale for ranking
NOTABLE = {"contact": .2, "bump": .2, "late": 1, "brisk_close": 1, "close": 3, "held": 5, "in_the_way": 5, "waiting": 10,
           "walkway": 5, "wrong_side": 5, "metres": -10}


@dataclass
class Moment:
    seed: int
    t: int                      # tick at which the two plans led furthest apart
    driving: str                # which rulebook had brought the robot here
    apart: float                # [m] how far apart that was
    last: int                   # tick of the last disagreement that belongs to it
    change: dict = field(default_factory=dict)      # measure -> proposed minus today over the next half minute

    def harm(self, measure=None):
        """Above zero: the proposed rulebook did worse here. In units of `NOTABLE`."""
        return sum(v / NOTABLE[k] for k, v in self.change.items() if k in NOTABLE and measure in (None, k))


def apart(robot, plan, other, now):
    """[m] How far apart two plans for the same robot lead, as far as both look ahead."""
    steps = [p.steps if p else robot.steps for p in (plan, other)]                  # no plan: it finishes what it has begun
    ends = [s[-1].t1 for s in steps if s] or [now]
    ways = [{"cell": robot.cell, "heading": robot.heading, "steps": s} for s in steps]
    return max(math.dist(pose(ways[0], t)[:2], pose(ways[1], t)[:2]) for t in range(now, min(ends) + 1))


def drivers(books):
    today = Driver(books[0])
    return dict(zip(SIDES, (today, Driver(books[1], like=today))))


def outcome(rows):
    """What happened in a stretch of rows, as plain totals."""
    return {"contact": sum(row["gap"] < 0 for row in rows), "bump": sum(row["bump"] for row in rows),
            "late": sum(row["late"] for row in rows),
            "close": TICK * sum(row["gap"] < ARM for row in rows),
            "brisk_close": TICK * sum(row["gap"] < ARM and row["speed"] > BRISK for row in rows),
            **{k: TICK * sum(row[k] for row in rows) for k in ("held", "in_the_way", "waiting", "walkway", "wrong_side")},
            "metres": rows[-1]["metres"] - rows[0]["metres"]}


def went_wrong(rows):
    return sum((row["gap"] < 0) + row["bump"] + row["late"] for row in rows)


def day(scene, seed, ticks, driver, driving, ask=True):
    """One day with `driving` at the wheel. Returns its numbers and, if asked, the moments at which the other would differ.

    Both futures are driven for a few of them: first those after which something went wrong, then the widest apart."""
    me, other = driver[driving], driver[SIDES[driving == SIDES[0]]]
    moments, asked, differed, saved = [], [0], [0], []

    def planner(sim, robot, without=()):
        plan = me(sim, robot, without)
        if not ask:
            return plan
        gap = apart(robot, plan, other(sim, robot, without), sim.now)
        asked[0] += 1
        if gap >= DIFFERENT:
            differed[0] += 1
            if not moments or sim.now - moments[-1].last > SAME:
                moments.append(Moment(seed, sim.now, driving, gap, sim.now))
            m = moments[-1]
            m.last = sim.now
            if gap > m.apart:
                m.t, m.apart = sim.now, gap
        return plan

    sim = Simulation(scene, me.book, seed, planner=planner, explain=False)
    record = Recorder(sim)
    for t in range(ticks):
        if ask and t % SAVE == 0:
            saved.append(me.take_over(sim))
        record.step()
    fit = [m for m in moments if m.t + FUTURE <= ticks]
    for m in sorted(fit, key=lambda m: (-went_wrong(record.rows[m.t:m.t + SOON]), -m.apart))[:MOST]:
        there = me.take_over(saved[m.t // SAVE])
        while there.now < m.t:
            there.step()
        mine = outcome(record.rows[m.t:m.t + FUTURE])
        theirs = outcome(Recorder(other.take_over(there)).run(FUTURE).rows)
        new, old = (theirs, mine) if driving == SIDES[0] else (mine, theirs)
        m.change = {k: new[k] - old[k] for k in new}
    return {"seed": seed, "driving": driving, "asked": asked[0], "differed": differed[0],
            **summary(record.rows), "moments": moments}


# ---- choosing what to show -------------------------------------------------------------------------------------------

def weigh(moment, weights=()):
    """[(measure, harm)], the most notable first. `weights`: measures that count double."""
    return sorted(((k, moment.harm(k) * (1 + (k in weights))) for k in moment.change if k in NOTABLE), key=lambda kv: -abs(kv[1]))


def telling(moments, weights=()):
    """[(kind, moment)]: the best case for the change, the best case against it, and what usually happens.

    `weights`: measures that count double, because they were asked for or because they decided the verdict.
    """
    def harm(m):
        return sum(v for _, v in weigh(m, weights))
    pool = []
    for m in sorted((m for m in moments if m.change), key=lambda m: -abs(harm(m))):
        if not any(m.seed == n.seed and abs(m.t - n.t) < 2 * SAME for n in pool):      # both runs came by here
            pool.append(m)
    pool.sort(key=harm)
    if not pool:
        return []
    out = [("against", pool.pop())] if harm(pool[-1]) > .5 else []
    if pool and harm(pool[0]) < -.5:
        out.append(("for", pool.pop(0)))
    if pool:
        usual = [m for m in pool if m.apart >= 1] or pool
        middle = sorted(map(harm, pool))[len(pool) // 2]
        out.append(("usual", min(usual, key=lambda m: (abs(harm(m) - middle), -m.apart))))
    return out


def replay(scene, driver, m: Moment, ticks=round(20 / TICK)):
    """Drive up to the moment once more, then both futures, writing down everything needed to draw and explain them."""
    me = driver[m.driving]
    sim = Simulation(scene, me.book, m.seed, planner=me, explain=False)
    while sim.now < m.t:
        sim.step()
    out = {}
    for side in SIDES:
        twin = driver[side].take_over(sim)
        twin.explain = True                                 # which rules shape the plan, at every tick
        rows = Recorder(twin).run(ticks).rows
        pictures = film(twin)
        for i, row in enumerate(rows):
            for who in row["startled"]:                     # comes into view at the end of tick i
                pictures["people"][who]["late"].append(2 * i + 2)
        out[side] = {**pictures, "told": outcome(rows),
                     "starts": next((i * TICK for i, row in enumerate(rows) if not row["waiting"]), None)}
    return out


def film(sim):
    """A run as plain numbers, two pictures per tick."""
    out = {"robot": [], "people": {m.name: {"kind": m.kind, "at": [], "late": []} for m in sim.movers}, "plan": [], "boxes": [], "why": [], "goal": []}
    for f, g in zip(sim.log, sim.log[1:] + sim.log[-1:]):
        r = f["robots"][sim.watch]
        for k in (0, .5):
            out["robot"].append([round(v, 2) for v in pose(r, f["t"] + k)])
            for name, m in f["movers"].items():
                out["people"][name]["at"].append([round(a + (b - a) * k, 2) for a, b in zip(m["pos"], g["movers"][name]["pos"])])
        ahead = [s for s in r["steps"] if s.t1 > f["t"]]
        out["plan"].append([sum(s.t1 <= r["commit"] for s in ahead), *(s.b for s in ahead)])
        out["boxes"].append([[*b, int(b in f["known"])] for b in f["boxes"]])
        out["why"].append(f["why"])
        out["goal"].append(r["goal"])
    return out
