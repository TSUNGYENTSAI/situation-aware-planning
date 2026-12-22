"""One or more robots in a warehouse they share with people, one shared map, one rulebook.

The robot knows the building, but not what is lying around or who is walking there until it sees it. Twice a second
it looks, updates its map and plans again. If somebody steps into the piece of floor it is just driving onto, it
stops where it is.

Between robots the grid plan is safe by construction: every robot always owns a reserved piece of plan that ends at
a place where it may stand, and no two reserved pieces overlap. People do not make reservations, so towards them
safety rests on seeing, predicting and stopping, and is measured rather than claimed.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field, replace

from .people import Mover, Outlook
from .rules import Constraints, Rulebook
from .search import TICK, Moves, Plan, Step, cost_to_go, search
from .world import DIRS, World, load_scene

FOREVER = 10 ** 9


@dataclass
class Robot:
    name: str
    cell: tuple
    heading: str
    goals: list = field(default_factory=list)
    urgent: bool = False
    roam: str | None = None          # keep serving random stations whose name starts with one of these letters
    goal: tuple | None = None
    steps: list = field(default_factory=list)
    commit: int = 0
    end: int = 0
    waited: int = 0
    patience_used: int = 0
    busy: int = 0                    # tick until which it is being served at a station
    done: int = 0
    note: Plan | None = None
    things: set = field(default_factory=set)       # cells where something is known to stand or lie
    outlook: Outlook | None = None                 # where the people it sees will be
    seen: list = field(default_factory=list)       # the people and forklifts in view
    ledger: dict = field(default_factory=dict)     # rule id -> how much of it this robot has used up so far


class SharedMap:
    """What every robot knows about the others: reserved space, and what they intend to do after that."""

    def __init__(self, world, book, robots):
        self.world, self.book, self.robots = world, book, robots
        self.solid, self.soft, self._first = {}, {}, {}

    def publish(self, now):
        self.solid, self.soft, self._first = {}, {}, {}
        resting = {}
        for r in self.robots:
            rest, t = r.cell, now
            for s in r.steps:
                if s.t0 < r.commit:
                    self._add(self.solid, r, s)
                    rest, t = s.b, s.t1
            self.solid.setdefault(rest, []).append((t, FOREVER, r))
            resting[rest] = r
        for r in self.robots:
            claim, complete = [], 0
            for s in r.steps:
                if s.t0 >= r.commit:
                    if any(resting.get(c, r) is not r for c in s.cells):
                        break                      # somebody stands in the way of this part
                    claim.append(s)
                    if self.book.may_stop(self.world, s.b, s.heading):
                        complete = len(claim)
            for s in claim[:complete]:             # a claim counts only as far as it can be carried through
                self._add(self.soft, r, s)

    @staticmethod
    def _add(table, r, s):
        for c in s.cells:
            table.setdefault(c, []).append((s.t0, s.t1, r))

    def held(self, me, s) -> bool:
        return any(r is not me and s.t0 < t1 and t0 < s.t1 and (s.solid or t1 < FOREVER)
                   for c in s.cells for t0, t1, r in self.solid.get(c, ()))

    def promised(self, me, s) -> bool:
        return any(r is not me and s.t0 < t1 and t0 < s.t1 and self._goes_first(r, me)
                   for c in s.cells for t0, t1, r in self.soft.get(c, ()))

    def may_rest(self, me, cell, t) -> bool:
        return all(r is me or t1 <= t for _, t1, r in self.solid.get(cell, ()))

    def _goes_first(self, a, b):
        key = (a.name, b.name)
        if key not in self._first:
            self._first[key] = self.book.goes_first(self.world, a, b)
        return self._first[key]


class Simulation:
    """`planner(sim, robot, without=())` may be anything that returns a Plan; the default is the search."""
    moves = Moves               # works out the map-only part of every step; may be replaced by something faster

    def __init__(self, scene: dict | str, book: Rulebook | None = None, seed=0, watch: str | None = None, planner=None, explain=True):
        self.scene = scene = load_scene(scene) if isinstance(scene, str) else scene
        self.world = World(scene)
        self.book = book or Rulebook(overrides=scene.get("rules"))
        self.planner, self.explain, self.seed = planner or plan_by_search, explain, seed
        # independent dice, so that what the robot does never changes what is thrown at it
        self.rng, self.dice = random.Random(f"jobs {seed}"), random.Random(f"things {seed}")
        self.robots = [Robot(r["id"], tuple(r["at"]) if isinstance(r["at"], list) else self.world.stations[r["at"]],
                             r.get("heading", "E"), list(r.get("goals", [])), r.get("urgent", False), r.get("roam"))
                       for r in scene["robots"]]
        self.shared = SharedMap(self.world, self.book, self.robots)
        self.known: set = set()                     # what the shared map says is lying around
        self.last_seen: dict = {}
        for r in self.robots:
            r.things = self.known
        self.script = sorted(scene.get("boxes", []), key=lambda b: b.get("t", 0))
        self.litter = scene.get("litter")           # {every: s, last: [s, s], most: n}
        self.expires: dict = {}
        self.movers = []
        for kind, name in (("walker", "P"), ("forklift", "F")):
            for i in range(scene.get(kind + "s", 0)):
                rng = random.Random(f"{kind} {i} {seed}")
                at = rng.choice(sorted(c for c, p in self.world.places.items() if (
                    "walkway" in p.tags if kind == "walker" else p.dirs and not p.tags & {"single_lane", "junction", "crossing"})
                    and all(math.dist(c, r.cell) > 5 for r in self.robots)))
                self.movers.append(Mover(f"{name}{i + 1}", kind, at, rng))
        self.now, self._maps = 0, {}
        self.watch = watch or self.robots[0].name
        self.log: list[dict] = []

    # ---- the world changes, whether the robots see it or not ---------------------------------------------------
    def _events(self):
        now, world = self.now, self.world
        robots = [pose(vars(r), now)[:2] for r in self.robots]

        def clear(cell, room):
            return all(math.dist(cell, p) >= room for p in robots + [m.pos for m in self.movers]) and not any(
                t1 > now for _, t1, _ in self.shared.solid.get(cell, ()))
        for b in list(self.script):
            if b.get("t", 0) / TICK <= now and clear(tuple(b["at"]), 1.0):
                world.boxes.add(tuple(b["at"]))
                self.script.remove(b)
        for cell in [c for c, t in self.expires.items() if t <= now]:
            world.boxes.discard(cell)
            del self.expires[cell]
        if self.litter and self.dice.random() < TICK / self.litter["every"]:
            cell = self.dice.choice(sorted(c for c, p in world.places.items() if p.dirs and not p.tags & {"junction", "crossing"}))
            last = self.dice.uniform(*self.litter["last"])
            if len(self.expires) < self.litter["most"] and cell not in world.boxes and clear(cell, 3.0):
                world.boxes.add(cell)
                self.expires[cell] = now + last / TICK
        if now:
            robots += [pose(vars(r), now + 1)[:2] for r in self.robots]
            for m in self.movers:
                m.step(world, robots, self.movers, TICK)

    # ---- what the robots notice --------------------------------------------------------------------------------
    def _look(self):
        long, seen = self.book["patience"] / TICK, set()
        for r in self.robots:
            view = self.world.view(r.cell, self.book["sight"])
            seen |= view
            visible = [m for m in self.movers if m.cell in view or m.cells() & view]
            r.seen, r.outlook = visible, Outlook(self.world, visible, self.now, TICK)
        there = set(self.world.boxes) | {tuple(map(round, m.pos)) for m in self.movers if m.still >= long}
        self.last_seen.update(dict.fromkeys(seen & there, self.now))
        old = {c for c in self.known if self.now - self.last_seen[c] > self.book["memory"] / TICK}
        self.known -= old | (seen - there)          # gone, or not looked at for so long that we should go and see
        self.known |= seen & there

    def _next_goal(self, r):
        if r.goal and r.cell != r.goal or r.busy > self.now:
            return
        if r.goal:
            r.done, r.goal = r.done + 1, None
        taken = {q.goal for q in self.robots if q is not r} | {q.cell for q in self.robots}
        if r.goals:
            goal = r.goals[0]
            goal = self.world.stations[goal] if isinstance(goal, str) else tuple(goal)
            if goal not in taken:
                r.goals.pop(0)
                r.goal = goal
        elif r.roam:
            free = [c for n, c in sorted(self.world.stations.items()) if n[0] in r.roam and c not in taken]
            if free:
                r.goal = self.rng.choice(free)

    # ---- one robot thinks -------------------------------------------------------------------------------------
    def constraints(self, r, without=()):
        return Constraints(self.book, self.world, self.shared, r, without)

    def _running(self, r):
        return next((s for s in r.steps if s.t0 < self.now < s.t1), None)

    def _why(self, r, plan):
        """A rule matters right now if the plan would be different without it."""
        base, found = [(s.b, s.t1) for s in plan.steps], []
        for rule in self.book.rules.values():
            if rule["where"] in ("off_road", "someone_elses_station", "ticks", "turns", "across_lane"):
                continue
            other = self.planner(self, r, (rule["id"],))
            if other and [(s.b, s.t1) for s in other.steps] != base:
                found.append(rule["id"])
        return found

    def _paused(self, r):
        """Is the step it is in the middle of no longer allowed? Then it stands still for a tick."""
        s = self._running(r)
        if not s or s.a == s.b or self.constraints(r).free(replace(s, t0=self.now)):
            return []
        r.steps = [replace(s, t1=s.t1 + 1, pauses=s.pauses + (self.now,))]
        r.commit = r.end = s.t1 + 1
        return [rule["id"] for rule, fact in self.constraints(r)._forbid_now if fact(self.shared, r, replace(s, t0=self.now))]

    def step(self):
        now, why = self.now, []
        self.shared.publish(now)
        self._events()
        self._look()
        for r in self.robots:
            self._next_goal(r)
        for r in sorted(self.robots, key=lambda r: (-r.urgent, -r.waited, r.name)):
            self.shared.publish(now)
            if not r.goal or r.cell == r.goal:
                continue
            paused = self._paused(r)
            plan = None if paused else self.planner(self, r)
            if plan:
                r.steps, r.commit, r.end, r.note = plan.steps, plan.commit, plan.end, plan
                if r.name == self.watch and self.explain:
                    why = self._why(r, plan)
            elif paused:
                why = paused if r.name == self.watch else why
            else:
                self._keep_reserved(r)
            self._account(r)
        self._record(why)
        self.now += 1
        for r in self.robots:
            self._advance(r, self.now)

    def _keep_reserved(self, r):
        """No plan: finish what is reserved, as far as it is still allowed given what is known by now."""
        con, keep = self.constraints(r), []
        for s in r.steps:
            if s.t0 >= r.commit or s.t0 >= self.now and not (con.fixed(s) and con.free(s)):
                break
            keep.append(s)
        r.steps = keep
        r.commit = r.end = keep[-1].t1 if keep else self.now

    def _account(self, r):
        """Book every rule the step that starts now makes use of. Works for any planner."""
        for s in r.steps:
            if s.t0 == self.now:
                for rule, used in self.constraints(r).used(s):
                    r.ledger[rule] = r.ledger.get(rule, 0) + used

    def _advance(self, r, now):
        moved = False
        while r.steps and r.steps[0].t1 <= now:
            s = r.steps.pop(0)
            r.cell, r.heading = s.b, s.heading
            moved |= s.a != s.b
            if r.cell == r.goal and moved:
                r.busy = now + round(self.scene.get("service", 3.0) / TICK)
        moving = moved or any(s.a != s.b and now - 1 not in s.pauses for s in r.steps[:1])
        r.waited = 0 if moving or r.cell == r.goal or not r.goal else r.waited + 1
        r.patience_used = int(r.waited * TICK // self.book["patience"])

    def _record(self, why):
        frame = {"t": self.now, "boxes": sorted(self.world.boxes), "known": sorted(self.known), "why": why, "robots": {},
                 "movers": {m.name: {"kind": m.kind, "pos": m.pos, "vel": m.vel} for m in self.movers}}
        for r in self.robots:
            frame["robots"][r.name] = {
                "cell": r.cell, "heading": r.heading, "goal": r.goal, "urgent": r.urgent, "steps": list(r.steps),
                "commit": max(r.commit, self.now), "end": max(r.end, self.now), "waited": r.waited, "done": r.done,
                "expanded": r.note.expanded if r.note else 0}
        self.log.append(frame)

    def run(self, seconds=None):
        for _ in range(round((seconds or self.scene.get("seconds", 60)) / TICK)):
            self.step()
        return self.log


ANGLE = {d: math.atan2(v[1], v[0]) for d, v in DIRS.items()}


def pose(robot: dict, t: float):
    """Where a robot is at (fractional) tick t, following its steps literally."""
    for s in robot["steps"]:
        if s.t0 <= t <= s.t1:
            rolled = t - s.t0 - s.turned - sum(min(1.0, max(0.0, t - p)) for p in s.pauses)
            go = min(1.0, max(0.0, rolled / max(1e-9, s.t1 - s.t0 - s.turned - len(s.pauses))))
            return s.a[0] + go * (s.b[0] - s.a[0]), s.a[1] + go * (s.b[1] - s.a[1]), ANGLE[s.heading]
    return *robot["cell"], ANGLE[robot["heading"]]


def plan_by_search(sim: Simulation, r: Robot, without=()) -> Plan | None:
    now, running = sim.now, sim._running(r)
    start = (running.b, running.heading, running.t1) if running else (r.cell, r.heading, now)
    con = sim.constraints(r, without)
    key = (r.goal, frozenset(sim.known), frozenset(r.outlook.close[-1]), con.map_rules())
    if key not in sim._maps:
        if len(sim._maps) > 60:
            sim._maps.clear()
        sim._maps[key] = cost_to_go(con, r.goal, sim.moves(con))
    togo, moves = sim._maps[key]
    if start[:2] not in togo:                  # no way to the goal for now: nowhere is better than anywhere else,
        togo = {(c, h): sim.book.zero for c in sim.world.places for h in DIRS}         # so it ends up where it may wait
    plan = search(con, *start, now, r.goal, togo, moves)
    if plan and running:
        plan.steps.insert(0, running)
    return plan


__all__ = ["Simulation", "Robot", "SharedMap", "Step", "pose", "plan_by_search", "TICK"]
