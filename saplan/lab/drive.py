"""Lets two rulebooks meet the same situations.

`Driver` is one rulebook at the wheel. The same object can also be asked, in the middle of somebody else's run, what
it would do right now: the situation is then identical down to the last person, so a different answer can only come
from the rulebook.
"""
from __future__ import annotations

import copy
import inspect
import re
from dataclasses import replace
from functools import lru_cache

from ..facts import STATIC
from ..rules import Constraints
from ..search import Moves, duration
from ..sim import plan_by_search


class Driver:
    def __init__(self, book, like: Driver | None = None):
        """`like`: another driver whose map-only rules may be the same, so that both can share what follows from them."""
        self.book = book
        same = like and _map_part(like.book) == _map_part(book)
        self.maps, self.tables = (like.maps, like.tables) if same else ({}, {})

    def __call__(self, sim, robot, without=()):
        mine = sim.book, sim.shared.book, sim._maps
        sim.book, sim.shared.book, sim._maps, sim.moves = self.book, self.book, self.maps, self._moves
        try:
            return plan_by_search(sim, robot, without)
        finally:
            sim.book, sim.shared.book, sim._maps = mine
            del sim.moves

    def _moves(self, con):
        plain = all(_asks(fact) == "nothing" for _, fact in con._limit + con._cost)
        return QuickMoves(con, self.tables) if plain else Moves(con)

    def take_over(self, sim):
        """A copy of the whole situation, dice included, with this rulebook at the wheel from now on."""
        shared = (sim.book, sim.scene, sim.world.places, sim.world._seen_from, sim._maps, sim.planner)
        memo = {id(thing): thing for thing in shared}
        memo[id(sim.log)] = []
        twin = copy.deepcopy(sim, memo)
        twin.book = twin.shared.book = self.book
        twin.planner = self
        return twin


def _map_part(book):
    """Everything a cost-to-go depends on."""
    return [r for r in book.data["rules"] if r["where"] in STATIC or "limit" in r], book["levels"], book["speed"]


# ---- the same map-only moves as the engine's, worked out once instead of again for every box that turns up ----------

LATER = 10 ** 9                 # a tick at which everybody who is moving now has gone


@lru_cache(None)
def _asks(fact):
    """What a map-only fact wants to know about the robot: nothing, its goal, or something that changes on the way."""
    used = set(re.findall(r"\bme\b(?:\.(\w+))?", inspect.getsource(fact).split(":", 1)[1]))
    return "nothing" if not used else "goal" if used == {"goal"} else "more"


class QuickMoves(Moves):
    """A table of what never changes for this goal; on top of it, per map, only what depends on the things that lie and
    the people who stand around."""

    def __init__(self, con, tables):
        super().__init__(con)
        alone = copy.copy(con.me)
        alone.outlook = None                                # the same robot, seeing nobody
        self.passing = tuple(rule["id"] for rule, fact in con._forbid if _asks(fact) == "more")
        self.usual = Moves(Constraints(con.book, con.world, con.shared, alone, (*con._without, *self.passing)))
        self.usual.cache = tables.setdefault((con.map_rules(), con.me.goal), {})
        self.later = tables.setdefault((con.map_rules(), con.me.goal, "later"), {})
        self.forbid = [fact for rule, fact in con._forbid if rule["id"] in self.passing]
        self.people = con._limit_now if con.me.outlook and con.me.outlook.close[-1] else ()

    def __call__(self, a, h):
        if (a, h) not in self.cache:
            con, moves = self.con, self.usual(a, h)
            if self.people:
                if (a, h) not in self.later:                # the same steps, at a time when everybody who moves has gone
                    self.later[a, h] = [replace(s, t0=LATER, t1=LATER) for s, _, _ in moves]
                moves = [self._slowed(move, con._slowest(self.people, con.shared, late, move[0].limit))
                         for move, late in zip(moves, self.later[a, h])]
            for fact in self.forbid:
                moves = [move for move in moves if not fact(con.world, con.me, move[0])]
            self.cache[a, h] = moves
        return self.cache[a, h]

    def _slowed(self, move, limit):
        s, price, metres = move
        if limit == s.limit:
            return move
        s = replace(s, limit=limit, t1=duration(metres, limit, s.turned))
        return s, self.con.price(s), metres
