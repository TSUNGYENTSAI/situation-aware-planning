"""Turns rulebook.yaml into constraints on single steps. Knows forbid / no_stop / limit / cost, nothing else."""
from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path

import yaml

from . import facts
from .people import PREDICT

DEFAULT = Path(__file__).with_name("rulebook.yaml")


class Rulebook:
    def __init__(self, data: dict | None = None, overrides: dict | None = None):
        """`overrides` patches the file by dotted path, e.g. {"travel_direction.level": "courtesy"}."""
        self.data = copy.deepcopy(data) if data else yaml.safe_load(DEFAULT.read_text())
        self.rules = {r["id"]: r for r in self.data["rules"]}
        for path, value in (overrides or {}).items():
            *head, last = path.split(".")
            node = self.rules[head[0]] if head and head[0] in self.rules else self.data
            for key in head[(node is not self.data):]:
                node = node[key]
            node[last] = value
        self.levels = {name: i for i, name in enumerate(self.data["levels"])}
        self.zero = (0,) * len(self.levels)

    def __getitem__(self, key):
        return self.data[key]

    def select(self, kind: str, table: dict, without=()):
        return [(r, table[r["where"]]) for r in self.rules.values()
                if kind in r and r["where"] in table and r["id"] not in without]

    def may_stop(self, world, cell, heading, without=()) -> bool:
        """Do the rules allow standing here with this heading?"""
        return not any(fact(world, cell, heading) for _, fact in self.select("no_stop", facts.PLACE, without))

    def goes_first(self, world, a, b) -> bool:
        """Does robot a have right of way over robot b?"""
        for line in self["right_of_way"]:
            sign = facts.PRIORITY[line](world, a, b)
            if sign:
                return sign > 0
        return False


class Constraints:
    """The rulebook bound to one robot at one moment. This is all the search ever sees."""

    def __init__(self, book: Rulebook, world, shared, me, without=()):
        self.book, self.world, self.shared, self.me = book, world, shared, me
        self._forbid = book.select("forbid", facts.STATIC, without)
        self._limit = book.select("limit", facts.STATIC, without)
        self._cost = book.select("cost", facts.STATIC, without)
        self._limit_now = book.select("limit", facts.MOVING, without)
        self._forbid_now = book.select("forbid", facts.MOVING, without)
        self._cost_now = book.select("cost", facts.MOVING, without)
        self._without, self._stop_cache = without, {}

    def fixed(self, step) -> bool:
        """Map-only forbids."""
        return not any(f(self.world, self.me, step) for _, f in self._forbid)

    def free(self, step) -> bool:
        """Forbids that depend on where everybody is at that time."""
        return not any(f(self.shared, self.me, step) for _, f in self._forbid_now)

    def speed(self, step) -> float:
        """Map-only speed limit."""
        return self._slowest(self._limit, self.world, step, self.book["speed"])

    def speed_now(self, step, limit) -> float:
        """The same, given who is around at that time."""
        return self._slowest(self._limit_now, self.shared, step, limit)

    def speed_later(self, step) -> float:
        """The same, given who will still be standing around when everybody who is moving has gone."""
        if not self.me.outlook:
            return self.speed(step)
        late = self.me.outlook.now + PREDICT + 1
        return self.speed_now(replace(step, t0=late, t1=late), self.speed(step))

    def _slowest(self, rules, about, step, limit):
        for rule, fact in rules:
            found = fact(about, self.me, step)
            if found:
                limit = min(limit, found if rule["limit"] == "zone" else rule["limit"])
        return limit

    def price(self, step) -> tuple:
        """Map-only costs, one number per level."""
        return self._sum(self._cost, self.world, step)

    def price_now(self, step) -> tuple:
        """Costs that depend on where everybody is at that time."""
        return self._sum(self._cost_now, self.shared, step)

    def delay(self, ticks) -> tuple:
        """What it costs to be slower than the map alone would allow."""
        time = self.book.rules["time"]
        return tuple(ticks * time["cost"] * (level == time["level"]) for level in self.book.levels)

    def _sum(self, rules, about, step):
        total = list(self.book.zero)
        for rule, fact in rules:
            total[self.book.levels[rule["level"]]] += rule["cost"] * fact(about, self.me, step)
        return tuple(total)

    def may_stop(self, cell, heading) -> bool:
        key = (cell, heading)
        if key not in self._stop_cache:
            self._stop_cache[key] = self.book.may_stop(self.world, cell, heading, self._without)
        return self._stop_cache[key]

    def may_rest(self, cell, t) -> bool:
        """Can this place be kept from tick t on, without being in somebody's reserved way?"""
        return not self._forbid_now or self.shared.may_rest(self.me, cell, t)

    def map_rules(self) -> tuple:
        """Which rules a cost-to-go depends on (decides whether a computed cost-to-go can be reused)."""
        return tuple(rule["id"] for rule, _ in self._forbid + self._limit + self._cost + self._limit_now)

    def used(self, step):
        """(rule id, amount) for everything this step breaks or pays for. The basis for judging any driver."""
        for rules, about in ((self._forbid, self.world), (self._forbid_now, self.shared)):
            yield from ((rule["id"], 1) for rule, fact in rules if fact(about, self.me, step))
        for rules, about in ((self._cost, self.world), (self._cost_now, self.shared)):
            yield from ((rule["id"], rule["cost"] * n) for rule, fact in rules if (n := fact(about, self.me, step)))

    def broken(self, step):
        """(kind, rule id) for every forbid this step breaks and every limit it is too fast for. Judges any driver."""
        for rules, about in ((self._forbid, self.world), (self._forbid_now, self.shared)):
            yield from (("forbid", rule["id"]) for rule, fact in rules if fact(about, self.me, step))
        if step.a != step.b:
            for rules, about in ((self._limit, self.world), (self._limit_now, self.shared)):
                yield from (("limit", rule["id"]) for rule, fact in rules
                            if step.limit > self._slowest([(rule, fact)], about, step, step.limit))
