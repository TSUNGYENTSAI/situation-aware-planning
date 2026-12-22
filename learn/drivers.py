"""Turns proposals ("this move, at this pace") into something the simulator can drive, with or without the rulebook.

A driver is anything that proposes [(move, pace), ...], best first. The plain driver does what comes first. The guarded
driver takes the first proposal the rulebook allows. The guard knows no situation and no manoeuvre: it asks the same
`Constraints` as the search does, and it never looks for a route.
"""
from __future__ import annotations

import heapq
from itertools import count

from saplan.search import TICK, Moves, Plan, Step, candidate_moves, cost_to_go, duration
from saplan.sim import plan_by_search

MOVES = ("stay", "ahead", "left", "right", "back", "slide left", "slide right")     # the order of candidate_moves
PACES = (0.6, 0.8, 1.2)                                                             # [m/s]
STAY = 0


def build(cell, heading, now, move, pace) -> Step:
    b, d, cells, turned, metres = list(candidate_moves(cell, heading))[move]
    return Step(cell, b, d, now, now + duration(metres, pace, turned), cells, turned, True, pace)


def name_of(step, heading) -> tuple:
    """The opposite of `build`: which move and which pace is this step, for a robot that had this heading?"""
    move = next(i for i, m in enumerate(candidate_moves(step.a, heading)) if (m[0], m[1]) == (step.b, step.heading))
    return move, max((p for p in PACES if p <= step.limit + 1e-6), default=PACES[0])


def guard(con, moves, wanted, now):
    """The first wanted step that breaks no `forbid`, slowed down to every `limit`, from which the robot can still get
    to a place where it may stop. None if there is no such step."""
    late = now + round(con.book["horizon"]["max"] / TICK)
    for step in wanted:
        if con.fixed(step):
            step = slowed(con, step)
            if con.free(step) and leads_to_a_stop(con, moves, step, late):
                return step
    return None


def slowed(con, step):
    while step.a != step.b:
        limit = con.speed_now(step, con.speed(step))
        if step.limit <= limit:
            break
        metres = 1.0 if len(step.cells) == 2 else 2 ** .5
        step = Step(step.a, step.b, step.heading, step.t0, step.t0 + duration(metres, limit, step.turned), step.cells,
                    step.turned, True, limit)
    return step


def leads_to_a_stop(con, moves, step, late) -> bool:
    """Can the robot go on from the end of this step, by allowed steps only, to a place where it may stop?"""
    order, seen = count(), set()
    todo = [(step.t1, next(order), step.b, step.heading)]
    while todo:
        t, _, cell, h = heapq.heappop(todo)
        if (cell, h, t) in seen or t > late:
            continue
        seen.add((cell, h, t))
        if con.may_stop(cell, h) and con.may_rest(cell, t):
            return True
        for s0, _, metres in moves(cell, h):
            s = Step(s0.a, s0.b, s0.heading, t, t + s0.t1, s0.cells, s0.turned)
            if metres:
                s.t1 = t + duration(metres, con.speed_now(s, s0.limit), s0.turned)
            if con.free(s):
                heapq.heappush(todo, (s.t1, next(order), s.b, s.heading))
    return False


class Driver:
    """A `planner` for `Simulation`: one decision at a time, no plan beyond it."""

    def __init__(self, propose, guarded=False):
        self.propose, self.guarded = propose, guarded
        self.log = []                       # (tick, what it wanted, what it did, the rule that stood in between)
        self._asked, self._moves = (None, None), (None, None)

    def __call__(self, sim, r, without=()):
        running = sim._running(r)
        if running:
            return Plan([running], running.t1, running.t1, sim.book.zero)
        if self._asked[0] != (sim, sim.now):
            self._asked = (sim, sim.now), [build(r.cell, r.heading, sim.now, *p) for p in self.propose(sim, r)]
        wanted, why = self._asked[1], None
        step = stay = build(r.cell, r.heading, sim.now, STAY, PACES[-1])
        if self.guarded:
            con, moves = self._rules(sim, r, without)
            step = guard(con, moves, wanted, sim.now) or stay
            if (step.b, step.heading) != (wanted[0].b, wanted[0].heading):
                why = next((rule for kind, rule in con.broken(wanted[0]) if kind == "forbid"), "nowhere to stop")
        elif any(c not in sim.world.places for c in wanted[0].cells):
            why = "floor_only"                          # not obedience: nobody drives through a rack
        else:
            step = wanted[0]
        if not without:
            self.log.append((sim.now, wanted[0], step, why))
        return Plan([step], step.t1, step.t1, sim.book.zero)

    def _rules(self, sim, r, without):
        con = sim.constraints(r, without)
        if self._moves[0] != (key := map_key(sim, r, con)):
            self._moves = key, Moves(con)
        self._moves[1].con = con
        return con, self._moves[1]


def map_key(sim, r, con):
    """What the map-only part of a step depends on; the same key as in `plan_by_search`."""
    return r.goal, frozenset(sim.known), frozenset(r.outlook.close[-1]), con.map_rules()


def rules(sim, r, without=()):
    """Driver 1: the search. Same plans as `plan_by_search`, which would redo the whole map whenever something moved;
    this redoes only the steps near a cell that changed, which makes collecting and evaluating a few times faster."""
    con = sim.constraints(r, without)
    key = map_key(sim, r, con)
    if key not in sim._maps:
        moves, old = Moves(con), getattr(sim, "_last_map", None)
        if old and old[0][3] == key[3]:
            changed = (old[0][1] ^ key[1]) | (old[0][2] ^ key[2]) | {old[0][0], r.goal}
            near = {(x + i, y + j) for x, y in changed for i in range(-2, 3) for j in range(-2, 3)}
            moves.cache = {k: v for k, v in old[1].cache.items() if k[0] not in near}
        sim._maps[key], sim._last_map = cost_to_go(con, r.goal, moves), (key, moves)
    return plan_by_search(sim, r, without)


def expert(sim, r):
    """Proposes the first step of the search. Used for labels, and to test everything here without a network."""
    plan = rules(sim, r)
    step = next((s for s in plan.steps if s.t0 == sim.now), None) if plan else None
    if step is None:
        return [(STAY, PACES[-1])]
    return [name_of(step, r.heading), (STAY, PACES[-1])]
