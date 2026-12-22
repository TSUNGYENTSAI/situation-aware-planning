"""Lets two rulebooks meet the same situations.

`Driver` is one rulebook at the wheel. The same object can also be asked, in the middle of somebody else's run, what
it would do right now: the situation is then identical down to the last person, so a different answer can only come
from the rulebook.
"""
from __future__ import annotations

import copy
import inspect
import re
from functools import lru_cache

from ..facts import STATIC
from ..rules import Constraints
from ..search import Moves, cost_to_go, duration
from ..sim import plan_by_search


class Driver:
    def __init__(self, book, like: Driver | None = None):
        """`like`: another driver whose map-only rules may be the same, so that both can share what follows from them."""
        self.book = book
        same = like and _map_part(like.book) == _map_part(book)
        self.maps, self.tables = (like.maps, like.tables) if same else ({}, {})

    def __call__(self, sim, robot, without=()):
        mine = sim.book, sim.shared.book, sim._maps
        sim.book, sim.shared.book, sim._maps = self.book, self.book, self.maps
        try:
            con = sim.constraints(robot, without)
            key = robot.goal, frozenset(sim.known), con.map_rules()
            if key not in self.maps:
                if len(self.maps) > 60:
                    self.maps.clear()
                self.maps[key] = cost_to_go(con, robot.goal, layered_moves(con, robot.goal, self.tables))
            return plan_by_search(sim, robot, without)
        finally:
            sim.book, sim.shared.book, sim._maps = mine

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
    return [r for r in book.data["rules"] if r["where"] in STATIC], book["levels"], book["speed"]


# ---- the same map-only moves as the engine's, worked out once instead of again for every box that turns up ----------

@lru_cache(None)
def _asks(fact):
    """What a map-only fact wants to know about the robot: nothing, its goal, or something that changes on the way."""
    used = set(re.findall(r"\bme\b(?:\.(\w+))?", inspect.getsource(fact).split(":", 1)[1]))
    return "nothing" if not used else "goal" if used == {"goal"} else "more"


def layered_moves(con, goal, tables):
    """The map-only forbids that ask about the robot are laid over a table of everything else."""
    if any(_asks(fact) != "nothing" for _, fact in con._limit + con._cost):
        return Moves(con)
    goal_rules, more_rules = ([(rule["id"], fact) for rule, fact in con._forbid if _asks(fact) == want] for want in ("goal", "more"))
    general = Moves(Constraints(con.book, con.world, con.shared, con.me, (*con._without, *(i for i, _ in goal_rules + more_rules))))
    general.cache = tables.setdefault(con.map_rules(), {})
    for_goal = Without(con, general, goal_rules)
    for_goal.cache = tables.setdefault((con.map_rules(), goal), {})
    return Without(con, for_goal, more_rules)


class Without(Moves):
    """`moves`, minus those a few more rules forbid."""

    def __init__(self, con, moves, rules):
        super().__init__(con)
        self.moves, self.facts = moves, [fact for _, fact in rules]

    def __call__(self, a, h):
        if (a, h) not in self.cache:
            self.cache[a, h] = [move for move in self.moves(a, h)
                                if not any([fact(self.con.world, self.con.me, move[0]) for fact in self.facts])]
        return self.cache[a, h]
