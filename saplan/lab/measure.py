"""What a day looked like from outside. Nothing here asks the rulebook, so every rulebook is judged by the same yardstick."""
from __future__ import annotations

import math
from collections import deque

from ..people import KINDS
from ..search import TICK
from ..sim import pose
from ..world import BACK, DIRS

ROBOT, THING = 0.33, 0.30       # radius of the robot, half the size of a box [m]
ARM = 0.5                       # [m] of air between robot and person: closer than this while moving is a close pass
BRISK = 0.7                     # [m/s] faster than this is not walking pace any more
REACT, BRAKE = 0.5, 0.5         # [s], [m/s2] what a real, loaded robot needs to stop; the simulated one stops at once
FINE = 6                        # looks per tick

# measure -> (name, unit, which way is better, decimals)
MEASURES = {
    "jobs": ("jobs done", "per hour", "more", 1),
    "contacts": ("contacts while moving", "", "less", 0),
    "bumps": ("runs into things", "", "less", 0),
    "late": ("people seen too late to stop", "per hour", "less", 1),
    "brisk_close": ("passing people closely, faster than walking pace", "min per hour", "less", 2),
    "close": ("driving within half a metre of somebody", "min per hour", "less", 2),
    "held_up": ("people waiting for the robot", "min per hour", "less", 2),
    "in_the_way": ("standing in a junction or on a crossing", "min per hour", "less", 2),
    "on_main": ("standing on a main road", "min per hour", "less", 2),
    "waiting": ("standing still with a job to do", "% of the time", "less", 1),
    "longest_wait": ("longest standstill", "s", "less", 0),
    "wrong_side": ("driving on the wrong side", "min per hour", "less", 2),
    "walkway": ("driving on the walkway", "min per hour", "less", 2),
}


class Recorder:
    """Runs a simulation and keeps one row of plain numbers per tick."""

    def __init__(self, sim, name=None):
        self.sim, self.name, self.rows, self.fields = sim, name or sim.watch, [], {}
        self.trip, self.travelled = None, 0.0               # (goal, length) of the errand under way; metres of finished ones

    def run(self, ticks):
        for _ in range(ticks):
            self.step()
        return self

    def step(self):
        sim, before = self.sim, {m.name: m.pos for m in self.sim.movers}
        sim.step()
        frame = sim.log[-1]
        self.rows.append(self._row(frame, frame["robots"][self.name], frame["t"]))
        return frame

    def _row(self, frame, r, t):
        sim, world = self.sim, self.sim.world
        if len(self.rows):
            self._between(self.rows[-1], sim.log[-2], frame)
        here = pose(r, t)[:2]
        halfway = any(s.t0 < t < s.t1 for s in r["steps"])
        standing = bool(r["waited"]) and not halfway
        going = next((s for s in r["steps"] if s.t0 <= t < s.t1 and s.a != s.b), None)
        held = sum(1 for m in sim.movers if m.blocked and m.path and m._in_the_way([here]))
        return {"t": t, "gap": math.inf, "bump": False, "speed": 0.0, "late": 0, "waited": r["waited"] * TICK, "waiting": bool(r["waited"]),
                "in_the_way": standing and any(world.has(r["cell"], tag) for tag in ("junction", "crossing", "walkway")),
                "on_main": standing and world.has(r["cell"], "main"), "held": held, "done": r["done"], **self._progress(r, _floor(here)),
                "wrong_side": bool(going) and _against(world.places[going.b].dirs, going.heading),
                "walkway": bool(going) and world.has(going.b, "walkway")}

    def _between(self, row, f, g):
        """What happened between two frames while the robot itself was moving. Standing still is the safe state."""
        r, t, view = f["robots"][self.name], f["t"], self.sim.world.view
        path = [pose(r, t + k / FINE)[:2] for k in range(FINE + 1)]
        row["speed"] = sum(map(math.dist, path, path[1:])) / TICK
        for k, (here, there) in enumerate(zip(path, path[1:])):
            if math.dist(here, there) < 1e-6:
                continue
            row["bump"] |= any(math.dist(here, b) < ROBOT + THING for b in f["boxes"])
            for name, m in f["movers"].items():
                p = [a + (b - a) * k / FINE for a, b in zip(m["pos"], g["movers"][name]["pos"])]
                row["gap"] = min(row["gap"], math.dist(here, p) - ROBOT - KINDS[m["kind"]]["body"])
        # somebody comes into view: would a real robot still have stopped before reaching them?
        reach, stop = self.sim.book["sight"], row["speed"] * REACT + row["speed"] ** 2 / 2 / BRAKE
        seen, now = view(r["cell"], reach), view(g["robots"][self.name]["cell"], reach)
        for name, m in g["movers"].items():
            if stop and _floor(f["movers"][name]["pos"]) not in seen and _floor(m["pos"]) in now:
                row["late"] += math.dist(path[-1], m["pos"]) - ROBOT - KINDS[m["kind"]]["body"] < stop

    # ---- how far the errands got ---------------------------------------------------------------------------------
    def _progress(self, r, cell):
        goal = r["goal"]
        if goal is None:
            return {"metres": self.travelled, "jobs": float(r["done"])}
        if not self.trip or self.trip[0] != goal:
            self.travelled += self.trip[1] if self.trip else 0.0
            self.trip = goal, max(1.0, self._distance(goal, cell))
        there = 1 - min(1.0, self._distance(goal, cell) / self.trip[1])
        return {"metres": self.travelled + there * self.trip[1], "jobs": r["done"] + (there if r["cell"] != goal else 1.0)}

    def _distance(self, goal, cell):
        """Metres along the floor, whoever may drive there."""
        if goal not in self.fields:
            field, todo = {goal: 0}, deque([goal])
            while todo:
                a = todo.popleft()
                for dx, dy in DIRS.values():
                    b = a[0] + dx, a[1] + dy
                    if b in self.sim.world.places and b not in field:
                        field[b] = field[a] + 1
                        if not self.sim.world.has(b, "station"):
                            todo.append(b)
            self.fields[goal] = field
        return self.fields[goal][cell]


def _floor(pos):
    return tuple(map(round, pos))


def _against(dirs, heading):
    return heading not in dirs and BACK[heading] in dirs


def summary(rows) -> dict:
    """One number per measure. Rates are per hour of the robot's day."""
    hours = len(rows) * TICK / 3600
    minutes = {k: sum(row[k] for row in rows) * TICK / 60 / hours for k in ("in_the_way", "on_main", "wrong_side", "walkway")}
    touching = [row["gap"] < 0 for row in rows]
    return {"hours": hours, "jobs": rows[-1]["jobs"] / hours, **minutes,
            "contacts": sum(now and not before for before, now in zip([False] + touching, touching)),
            "bumps": sum(row["bump"] for row in rows),
            "late": sum(row["late"] for row in rows) / hours,
            "close": sum(row["gap"] < ARM for row in rows) * TICK / 60 / hours,
            "brisk_close": sum(row["gap"] < ARM and row["speed"] > BRISK for row in rows) * TICK / 60 / hours,
            "held_up": sum(row["held"] for row in rows) * TICK / 60 / hours,
            "waiting": 100 * sum(row["waiting"] for row in rows) / len(rows),
            "longest_wait": max(row["waited"] for row in rows)}
