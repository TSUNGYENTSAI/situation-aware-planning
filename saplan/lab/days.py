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
APART = round(10 / TICK)        # within this time we ask how far apart the two plans lead
SAME = round(4 / TICK)          # disagreeing again within this time is still the same moment
SAVE = round(10 / TICK)         # a copy of the world is put aside this often, to get back to a moment quickly
MOST = 6                        # moments per day whose two futures are driven
SIDES = "today", "proposed"

# how much of each counts as worth mentioning; brings unlike things on one scale for ranking
NOTABLE = {"contact": .2, "bump": .2, "late": 1, "brisk_close": 1, "close": 3, "held": 5, "in_the_way": 5, "waiting": 10,
           "walkway": 5, "wrong_side": 5, "metres": -10}


@dataclass
class Moment:
    seed: int
    t: int                      # tick
    driving: str                # which rulebook had brought the robot here
    lasted: int = 1             # ticks until they agreed again
    apart: float = 0.0          # [m] how far apart the two plans lead within ten seconds
    change: dict = field(default_factory=dict)      # measure -> proposed minus today over the next half minute

    def harm(self, measure=None):
        """Above zero: the proposed rulebook did worse here. In units of `NOTABLE`."""
        return sum(v / NOTABLE[k] for k, v in self.change.items() if k in NOTABLE and measure in (None, k))


def reserved(plan):
    return plan and [(s.b, s.heading, s.t1) for s in plan.steps if s.t0 < plan.commit]


def apart(robot, plan, other, now):
    where = [{"cell": robot.cell, "heading": robot.heading, "steps": p.steps if p else []} for p in (plan, other)]
    ends = [(p.steps[-1].b if p and p.steps else robot.cell) for p in (plan, other)]
    spots = [[pose(w, t)[:2] if not w["steps"] or t <= w["steps"][-1].t1 else end for t in range(now, now + APART)]
             for w, end in zip(where, ends)]
    return max(map(math.dist, *spots))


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


def day(scene, seed, ticks, driver, driving, futures=True):
    """One day with `driving` at the wheel. Returns its numbers and the moments at which the other would differ."""
    me, other = driver[driving], driver[SIDES[driving == SIDES[0]]]
    moments, asked, saved = [], [0], []

    def planner(sim, robot, without=()):
        plan = me(sim, robot, without)
        answer = other(sim, robot, without)
        asked[0] += 1
        if reserved(plan) != reserved(answer):
            gap = apart(robot, plan, answer, sim.now)
            if moments and sim.now - moments[-1].t - moments[-1].lasted < SAME:
                last = moments[-1]
                last.lasted, last.apart = sim.now - last.t + 1, max(last.apart, gap)
            else:
                moments.append(Moment(seed, sim.now, driving, apart=gap))
        return plan

    sim = Simulation(scene, me.book, seed, planner=planner, explain=False)
    record = Recorder(sim)
    for t in range(ticks):
        if futures and t % SAVE == 0:
            saved.append(me.take_over(sim))
        record.step()
    fit = [m for m in moments if m.t + FUTURE <= ticks]
    for m in sorted(fit, key=lambda m: -m.apart)[:MOST] if futures else ():
        there = me.take_over(saved[m.t // SAVE])
        while there.now < m.t:
            there.step()
        mine = outcome(record.rows[m.t:m.t + FUTURE])
        theirs = outcome(Recorder(other.take_over(there)).run(FUTURE).rows)
        new, old = (theirs, mine) if driving == SIDES[0] else (mine, theirs)
        m.change = {k: new[k] - old[k] for k in new}
    return {"seed": seed, "driving": driving, "asked": asked[0], "differed": sum(m.lasted for m in moments),
            **summary(record.rows), "moments": moments}
