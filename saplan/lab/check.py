"""Is the rulebook itself in order? These checks need no driving, except the last two.

  wording    every fact, level and tie-breaker exists, and stands where the engine looks for it
  unserved   stations the rules leave no way to reach or to stop at, and the rules that together cause it
  alive      rules whose fact held at least once on anything the robot considered
  influence  how often a decision would have been different without a rule
"""
from __future__ import annotations

import functools
from collections import Counter

from .. import facts
from ..rules import Constraints, Rulebook
from ..search import TICK, cost_to_go
from ..sim import Simulation
from ..world import DIRS, World
from .days import DIFFERENT, apart
from .drive import Driver, QuickMoves

KINDS = {"forbid": (facts.STATIC, facts.MOVING), "limit": (facts.STATIC, facts.MOVING), "cost": (facts.STATIC, facts.MOVING),
         "no_stop": (facts.PLACE,)}
FIXED = {"floor_only", "time"}         # the engine leans on these two: they can be changed, but not left out
NEEDS = {"forbid": "a step", "limit": "a step", "cost": "a step", "no_stop": "a place"}


def wording(data) -> list[str]:
    """What is written wrong. The engine itself would silently skip most of these rules."""
    wrong, ids = [], [r["id"] for r in data["rules"]]
    known = {name for table in (facts.STATIC, facts.MOVING, facts.PLACE) for name in table}
    for r in data["rules"]:
        kinds = [k for k in KINDS if k in r]
        if not kinds:
            wrong.append(f"{r['id']}: says neither {', '.join(KINDS)}, so it does nothing")
        if r["where"] not in known:
            wrong.append(f"{r['id']}: there is no fact called {r['where']}")
            continue
        for k in kinds:
            if not any(r["where"] in table for table in KINDS[k]):
                wrong.append(f"{r['id']}: {k} needs a fact about {NEEDS[k]}, and {r['where']} is not one")
        if "cost" in r and r.get("level") not in data["levels"]:
            wrong.append(f"{r['id']}: there is no level called {r.get('level')}")
    wrong += [f"{i}: used for two rules, only the last one counts" for i in sorted(set(ids)) if ids.count(i) > 1]
    wrong += [f"right_of_way: there is no fact called {f}" for f in data["right_of_way"] if f not in facts.PRIORITY]
    wrong += [f"{i}: the engine needs a rule with this id" for i in sorted(FIXED - set(ids))]
    return wrong


class _Anyone:
    """A robot that knows of nothing on the floor and wants to get to `goal`."""
    things, outlook = frozenset(), None

    def __init__(self, goal):
        self.goal = goal


def _reached_from(book, world, goal, tables, without=()):
    """The stations from which the robot can get to `goal`. None at all if it may not stand there when it arrives."""
    con = Constraints(book, world, None, _Anyone(goal), without)
    togo, moves = cost_to_go(con, goal, QuickMoves(con, tables))
    arrivals = {s.heading for cell, h in togo for s, _, _ in moves(cell, h) if s.b == goal and s.a != goal}
    may_stand = any(book.may_stop(world, goal, h, without) for h in arrivals)
    return {name for name, cell in world.stations.items() if may_stand and any((cell, h) in togo for h in DIRS)}


def unserved(book: Rulebook, scene: dict) -> dict:
    """station -> ids of the rules that together make it impossible to serve: without any one of them it is not."""
    world, tables = World(scene), {}
    names, half = set(world.stations), len(world.stations) / 2
    sources = {name: _reached_from(book, world, cell, tables) | {name} for name, cell in world.stations.items()}
    lost = [n for n in sorted(names) if len(names - sources[n]) >= half or sum(n not in sources[m] for m in names) >= half]
    return {n: [i for i, rule in book.rules.items() if i not in FIXED and rule.keys() & {"forbid", "no_stop"}
                and _reached_from(book, world, world.stations[n], tables, (i,)) | {n} > sources[n]] for n in lost}


# ---- with some driving -----------------------------------------------------------------------------------------------

class _Watching(Rulebook):
    """Notes which rules' facts ever hold on a step or place the search looks at."""

    def __init__(self, data):
        super().__init__(data)
        self.alive = set()

    def select(self, kind, table, without=()):
        def noting(rule, fact):
            @functools.wraps(fact)
            def wrapped(*about):
                found = fact(*about)
                if found:
                    self.alive.add(rule["id"])
                return found
            return wrapped
        return [(rule, noting(rule, fact)) for rule, fact in super().select(kind, table, without)]


def alive(driver: Driver, scene, seed, ticks, every=8) -> Counter:
    """{rule id: at how many moments of a day its fact held on something the search looked at}"""
    watching, counts = _Watching(driver.book.data), Counter()
    spy, on_the_map = Driver(watching), {i for i, rule in driver.book.rules.items() if rule["where"] in facts.STATIC}

    def planner(sim, robot, without=()):
        if sim.now % every == 0:
            spy(sim, robot)
            counts.update(watching.alive)
            watching.alive &= on_the_map                    # what holds on the map keeps holding; the rest must show itself again
        return driver(sim, robot, without)

    Simulation(scene, driver.book, seed, planner=planner, explain=False).run(ticks * TICK)
    return counts


def influence(driver: Driver, scene, seed, ticks, every=8):
    """(decisions looked at, {rule id: how many of them would have been different without it})"""
    asked, counts = 0, dict.fromkeys((i for i in driver.book.rules if i not in FIXED), 0)

    def planner(sim, robot, without=()):
        nonlocal asked
        plan = driver(sim, robot, without)
        if sim.now % every == 0:
            asked += 1
            for i in counts:
                counts[i] += apart(robot, plan, driver(sim, robot, (i,)), sim.now) >= DIFFERENT
        return plan

    Simulation(scene, driver.book, seed, planner=planner, explain=False).run(ticks * TICK)
    return asked, counts
