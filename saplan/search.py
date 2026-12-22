"""Constraint-driven search over (cell, heading, time).

There is no overtake, give-way or detour branch here. The search only asks the constraints whether a step is
allowed, what it costs, and where stopping is allowed; manoeuvres are whatever comes out cheapest.

A plan has two parts. Up to `commit` it is *reserved*: other robots treat it as solid. It may only be reserved
up to a place where stopping is allowed, so the search keeps looking until it finds one. That makes the
prediction horizon a result of the situation instead of a tuning parameter.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from itertools import count

from .world import BACK, DIRS, LEFT, RIGHT

TICK = 0.5      # [s]
RESERVE = 0.85  # plan with this share of the speed limit, so that the controller can catch up


@dataclass(slots=True)
class Step:
    a: tuple            # from
    b: tuple            # to
    heading: str        # after the step
    t0: int             # ticks
    t1: int
    cells: tuple        # every cell the body may touch; a comes first
    turned: int = 0     # quarter turns made on the spot before moving
    solid: bool = True  # still inside the reserved part of the plan?
    limit: float = 0.0  # speed limit [m/s]
    pauses: tuple = ()  # ticks at which the robot stood still halfway, because somebody stepped in


@dataclass
class Plan:
    steps: list
    commit: int         # tick at which the reserved part ends (standing still at a legal place)
    end: int            # tick at which the prediction ends
    cost: tuple
    expanded: int = 0


def add(p, d):
    return p[0] + DIRS[d][0], p[1] + DIRS[d][1]


def candidate_moves(a, h):
    """(to, heading after, cells touched, quarter turns, metres)"""
    yield a, h, (a,), 0, 0.0
    for d, turned in ((h, 0), (LEFT[h], 1), (RIGHT[h], 1), (BACK[h], 2)):
        b = add(a, d)
        yield b, d, (a, b), turned, 1.0
    for side in (LEFT[h], RIGHT[h]):                       # slide into the neighbouring lane while driving
        b = add(add(a, h), side)
        yield b, h, (a, add(a, h), add(a, side), b), 0, math.sqrt(2)


def duration(metres, limit, turned):
    return turned + math.ceil(metres / (RESERVE * limit) / TICK - 0.2) if metres else 1


class Moves:
    """Map-only part of every step (allowed? how fast? static price?), computed once per goal and known map."""

    def __init__(self, con):
        self.con, self.cache = con, {}

    def __call__(self, a, h):
        key = (a, h)
        if key not in self.cache:
            out = []
            for b, d, cells, turned, metres in candidate_moves(a, h):
                s = Step(a, b, d, 0, 1, cells, turned)
                if not self.con.fixed(s):
                    continue
                s.limit = self.con.speed_later(s)
                s.t1 = duration(metres, s.limit, turned)
                out.append((s, self.con.price(s), metres))
            self.cache[key] = out
        return self.cache[key]


def cost_to_go(con, goal, moves=None):
    """What is still ahead of every (cell, heading), under the same prices. Judges plans beyond their end."""
    moves, back = moves or Moves(con), {}
    for cell in con.world.places:
        for h in DIRS:
            for s, price, _ in moves(cell, h):
                if s.a != s.b:
                    back.setdefault((s.b, s.heading), []).append(((cell, h), price))
    best = {(goal, h): con.book.zero for h in DIRS}
    heap = [(con.book.zero, (goal, h)) for h in DIRS]
    while heap:
        c, node = heapq.heappop(heap)
        if c > best[node]:
            continue
        for prev, price in back.get(node, ()):
            n = tuple(map(sum, zip(c, price)))
            if prev not in best or n < best[prev]:
                best[prev] = n
                heapq.heappush(heap, (n, prev))
    return best, moves


def search(con, start, heading, t_start, now, goal, togo, moves, max_nodes=30000) -> Plan | None:
    book = con.book
    commit_at = now + round(book["commit"] / TICK)
    look_min, look_max = (now + round(book["horizon"][k] / TICK) for k in ("min", "max"))
    root = (start, heading, t_start, True)
    if (start, heading) not in togo:
        return None
    best, parent, order = {root: book.zero}, {}, count()
    heap = [(togo[start, heading], 0, next(order), root)]
    commit_of, expanded = {}, 0
    while heap:
        f, _, _, node = heapq.heappop(heap)
        cell, h, t, solid = node
        g = best[node]
        if f > tuple(map(sum, zip(g, togo[cell, h]))):
            continue
        expanded += 1
        if expanded > max_nodes:
            return None
        standing = con.may_stop(cell, h) and con.may_rest(cell, t)
        if solid and (t >= commit_at or cell == goal) and standing:
            solid = False                                  # from here on the plan is a forecast
            commit_of[node] = t
        done = (cell == goal and standing) or (not solid and t >= look_min and con.may_stop(cell, h)) or (
            t >= look_max and con.may_rest(cell, t))
        if done:
            return _unroll(node, parent, commit_of, g, expanded)
        for s0, price, metres in moves(cell, h):
            s = Step(s0.a, s0.b, s0.heading, t, t + s0.t1, s0.cells, s0.turned, solid, s0.limit)
            if metres:
                s.limit = con.speed_now(s, s0.limit)
                s.t1 = t + duration(metres, s.limit, s0.turned)
            nxt = (s.b, s.heading, s.t1, solid)
            if (s.b, s.heading) not in togo or not con.free(s):
                continue
            n = tuple(map(sum, zip(g, price, con.price_now(s), con.delay(s.t1 - t - s0.t1))))
            if nxt not in best or n < best[nxt]:
                best[nxt], parent[nxt] = n, (node, s)
                heapq.heappush(heap, (tuple(map(sum, zip(n, togo[s.b, s.heading]))), -s.t1, next(order), nxt))
    return None


def _unroll(node, parent, commit_of, cost, expanded):
    end, steps, commit = node[2], [], None
    chain = [node]
    while chain[-1] in parent:
        prev, step = parent[chain[-1]]
        steps.append(step)
        chain.append(prev)
    for n in reversed(chain):
        if n in commit_of:
            commit = commit_of[n]
            break
    return Plan(steps[::-1], end if commit is None else commit, end, cost, expanded)
