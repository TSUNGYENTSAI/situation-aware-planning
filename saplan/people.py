"""Everybody who does not follow our rulebook: people on foot and human-driven forklifts.

They have their own errands, change their mind, stop without warning and publish no plans. A robot only knows
about the ones it can see, and predicts them the plain way: they keep going as they do now for a few seconds.
"""
from __future__ import annotations

import heapq
import math

from .world import BACK, DIRS, World

PREDICT = 8          # ticks a moving person is extrapolated; after that we admit we do not know
CLOSE = 1.6          # [m] what counts as close to somebody
MARGIN = 0.04        # [m] added to a body; a forklift in the middle of its lane must not spill into the next one
# gap / side: how much room it keeps ahead / beside itself, from centre to centre
KINDS = {"walker": {"speed": 1.1, "body": 0.25, "gap": 0.9, "side": 0.75},
         "forklift": {"speed": 1.0, "body": 0.45, "gap": 2.4, "side": 0.9}}


class Mover:
    def __init__(self, name, kind, cell, rng):
        self.name, self.kind, self.rng = name, kind, rng
        self.pos, self.vel = (float(cell[0]), float(cell[1])), (0.0, 0.0)
        self.cell, self.path = cell, []
        self.speed = KINDS[kind]["speed"] * rng.uniform(.8, 1.15)
        self.body, self.gap, self.side = (KINDS[kind][k] for k in ("body", "gap", "side"))
        self.dwell, self.blocked, self.still = 0, 0, 0

    def cells(self) -> set:
        """The floor cells the body is in. Whoever sees one of them sees somebody."""
        (x, y), b = self.pos, self.body
        return {(round(x + i), round(y + j)) for i, j in ((0, 0), (b, 0), (-b, 0), (0, b), (0, -b))}

    # ---- errands -------------------------------------------------------------------------------------------
    def _likes(self, world: World, a, b, d):
        """Cost of walking / driving from a to b, None if it would not do that."""
        p = world.places.get(b)
        if p is None or "station" in p.tags or b in world.boxes:
            return None
        if self.kind == "walker":
            return 1.0 if p.tags & {"walkway", "crossing"} else 3.0
        if not p.dirs or "single_lane" in p.tags:
            return None
        against = BACK[d] in p.dirs and d not in p.dirs
        across = d not in p.dirs and BACK[d] not in p.dirs and "junction" not in p.tags
        return 1.0 + 9.0 * against + 3.0 * across

    def _route(self, world, goal, avoid=frozenset()):
        best, prev, heap = {self.cell: 0.0}, {}, [(0.0, self.cell)]
        while heap:
            c, a = heapq.heappop(heap)
            if a == goal:
                path = [a]
                while path[-1] in prev:
                    path.append(prev[path[-1]])
                return path[-2::-1]
            for d, (dx, dy) in DIRS.items():
                b = (a[0] + dx, a[1] + dy)
                like = None if b in avoid else self._likes(world, a, b, d)
                if like is not None and c + like < best.get(b, math.inf):
                    best[b], prev[b] = c + like, a
                    heapq.heappush(heap, (best[b], b))
        return []

    def _errand(self, world, avoid=frozenset()):
        if self.kind == "walker":
            walk = [c for c, p in world.places.items() if "walkway" in p.tags]
            pick = [c for c, p in world.places.items() if p.dirs and "main" not in p.tags and "crossing" not in p.tags]
            goal = self.rng.choice(sorted(pick if pick and self.rng.random() < .45 or not walk else walk))
        else:
            goal = self.rng.choice(sorted(c for c, p in world.places.items() if p.dirs and not p.tags & {"single_lane", "junction", "crossing"}))
        self.path = self._route(world, goal, avoid)

    # ---- moving ----------------------------------------------------------------------------------------------
    def _in_the_way(self, others):
        """Somebody closer than `gap` in the direction I am heading?"""
        tx, ty = self.path[0][0] - self.pos[0], self.path[0][1] - self.pos[1]
        n = math.hypot(tx, ty) or 1.0
        for (ox, oy) in others:
            dx, dy = ox - self.pos[0], oy - self.pos[1]
            along, side = (dx * tx + dy * ty) / n, abs(dx * ty - dy * tx) / n
            if 0 < along < self.gap and side < self.side:
                return True
        return False

    def step(self, world, robots, movers, seconds):
        self.vel = (0.0, 0.0)
        self.still += 1
        if self.dwell > 0:
            self.dwell -= 1
            return
        if self.path and any(c in world.boxes for c in self.path[:3]):
            self.path = self._route(world, self.path[-1])
        if not self.path:
            self._errand(world)
            if not self.path:
                return
        # people step around each other, drivers wait for people, everybody minds the robots
        watch = robots + [m.pos for m in movers if m is not self and (self.kind == "forklift" or m.kind == "forklift")]
        if self._in_the_way(watch):
            self.blocked += 1
            if self.blocked > 4:
                avoid = {(x, y) for rx, ry in watch for x in range(round(rx) - 1, round(rx) + 2)
                         for y in range(round(ry) - 1, round(ry) + 2) if math.hypot(x - rx, y - ry) < 1.0} - {self.cell}
                self._errand(world, avoid)
                self.blocked = 0
            return
        self.blocked = 0
        left, start = self.speed * seconds, self.pos
        while left > 1e-9 and self.path:
            tx, ty = self.path[0][0] - self.pos[0], self.path[0][1] - self.pos[1]
            n = math.hypot(tx, ty)
            go = min(left, n, 0.15)
            if self._in_the_way(watch):
                break
            self.pos = (self.pos[0] + tx / n * go, self.pos[1] + ty / n * go) if n else self.pos
            left -= go
            if go >= n - 1e-9:
                self.cell = self.path.pop(0)
        self.vel = ((self.pos[0] - start[0]) / seconds, (self.pos[1] - start[1]) / seconds)
        self.still = 0
        if not self.path:
            on_walkway = world.has(self.cell, "walkway")
            self.dwell = self.rng.randint(0, 6) if on_walkway else self.rng.randint(8, 26)


class Outlook:
    """Where the people a robot can see will be, tick by tick, as sets of floor cells."""

    def __init__(self, world: World, seen: list[Mover], now: int, tick: float):
        self.now, self.taken, self.close, self.crossing = now, [], [], {}
        for k in range(PREDICT + 2):
            taken, close = set(), set()
            for m in seen:
                moving = m.vel != (0.0, 0.0)
                if moving and k > PREDICT:
                    continue
                x, y = m.pos[0] + m.vel[0] * tick * k, m.pos[1] + m.vel[1] * tick * k
                for cx in range(math.floor(x - 2), math.ceil(x + 2) + 1):
                    for cy in range(math.floor(y - 2), math.ceil(y + 2) + 1):
                        gap = math.hypot(max(abs(cx - x) - .5, 0), max(abs(cy - y) - .5, 0))
                        if gap < m.body + MARGIN:
                            taken.add((cx, cy))
                        if gap < CLOSE - .5:
                            close.add((cx, cy))
                here = world.places.get((round(x), round(y)))
                if moving and here and here.crossing is not None:
                    self.crossing[here.crossing] = now + k + 1
            self.taken.append(taken)
            self.close.append(close)

    def _any(self, sets, cells, t0, t1):
        last = len(sets) - 1
        return any(c in sets[min(max(k - self.now, 0), last)] for k in range(t0, t1 + 1) for c in cells)

    def in_the_way(self, s) -> bool:
        return self._any(self.taken, s.cells[1:], s.t0 - 1, s.t1 + 1)

    def near(self, s) -> bool:
        return self._any(self.close, s.cells[1:], s.t0, s.t1)
