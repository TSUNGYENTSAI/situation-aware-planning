"""Accept, reject, or say that the days driven do not settle it.

How sure we are comes from drawing the driven days again and again, with repetition, and asking each time whether the
requirement would have held. Days are drawn as pairs, because both rulebooks drove the same ones.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import comb

import numpy as np

from .measure import MEASURES

DRAWS = 4000


@dataclass
class Finding:
    measure: str
    say: str
    status: str                     # met, broken, unsure, old (broken by today's rulebook just as much)
    today: float
    proposed: float
    sure: float | None = None       # share of redrawn sets of days in which the requirement holds
    note: str = ""


class Sample:
    """All days of both rulebooks, and what they would say if other days had been drawn."""

    def __init__(self, today, proposed):
        self.today, self.proposed, self.n = today, proposed, len(today)
        self.hours = sum(d["hours"] for d in proposed)
        self.draw = np.random.default_rng(1).integers(self.n, size=(DRAWS, self.n))

    def of(self, measure):
        return tuple(np.array([d[measure] for d in days], float) for days in (self.today, self.proposed))

    def worse(self, measure, percent=False):
        """(measured, redrawn): by how much the proposed rulebook is worse; negative means better."""
        a, b = self.of(measure)
        sign = 1 if MEASURES[measure][2] == "less" else -1
        d = sign * (b - a)
        scale = (100 / max(1e-9, a.mean()), 100 / np.maximum(1e-9, a[self.draw].mean(1))) if percent else (1, 1)
        return d.mean() * scale[0], d[self.draw].mean(1) * scale[1]

    def interval(self, measure):
        """Mean difference (proposed minus today) and the middle 95 % of what other draws of days give."""
        a, b = self.of(measure)
        return (b - a).mean(), *np.percentile((b - a)[self.draw].mean(1), [2.5, 97.5])


def judge(sample: Sample, requirement: dict, sure=95) -> Finding:
    measure, say = requirement["measure"], requirement["say"]
    a, b = sample.of(measure)
    if "worse_by" in requirement:
        percent = str(requirement["worse_by"]).endswith("%")
        margin = float(str(requirement["worse_by"]).rstrip("%"))
        worse, redrawn = sample.worse(measure, percent)
        share = float((redrawn <= margin).mean())
        status = "met" if share * 100 >= sure else "broken" if share * 100 <= 100 - sure else "unsure"
        note = ""
        if status == "unsure":
            more = sample.n * (1.645 * redrawn.std() / max(1e-9, abs(margin - worse))) ** 2
            note = f"about {_round(more)} days would settle it if the numbers stay like this" if more < 1000 else "right at the limit"
        return Finding(measure, say, status, a.mean(), b.mean(), share, note)
    # "never" and "at most": count the days on which it was not so
    total, limit = max if measure == "longest_wait" else sum, requirement.get("at_most", 0)
    before, after = int((a > limit).sum()), int((b > limit).sum())
    if not after:
        note = f"on none of {sample.n} days; what happens less than once in {sample.n / 3:.0f} days can be missed"
        return Finding(measure, say, "met", total(a), total(b), None, note)
    chance = sum(comb(before + after, k) for k in range(after, before + after + 1)) / 2 ** (before + after)
    status = "broken" if 100 * chance <= 100 - sure else "unsure" if after > before else "old"
    note = f"on {after} of {sample.n} days, today on {before}" + ("; too few to say whether the change is to blame" if status == "unsure" else "")
    return Finding(measure, say, status, total(a), total(b), None, note)


def _round(days):
    return int(np.ceil(days / 10) * 10)


def decide(findings, aim, changed, sure=95):
    """(verdict, reason). `aim`: a Finding about what was asked for, or None."""
    broken, unsure = ([f for f in findings if f.status == s] for s in ("broken", "unsure"))
    if not changed:
        return "no effect", "Not one decision came out differently."
    if broken:
        return "reject", ("It does what was asked for, but " if aim and aim.status == "met" else "With the change, ") + _and([price(f) for f in broken]) + "."
    if unsure:
        good = "It does what was asked for, but" if aim and aim.status == "met" else "It is not clear that it does what was asked for, and" if aim else "So far"
        return "not decided", f"{good} these days do not settle whether {_and([price(f) for f in unsure])}."
    if aim and aim.status != "met":
        return "not decided", "It breaks nothing, but it is not shown to do what was asked for."
    return "accept", "It does what was asked for and breaks nothing on the list." if aim else "It breaks nothing on the list."


def price(f):
    """What a finding costs, in words."""
    name, unit, _, digits = MEASURES[f.measure]
    if f.measure == "jobs":
        change = 100 * (f.proposed / f.today - 1)
        return f"the robot gets {abs(change):.0f} % {'less' if change < 0 else 'more'} done"
    return f"{name} goes from {f.today:.{digits}f} to {f.proposed:.{digits}f}{' ' + unit if unit else ''}"


def _and(items):
    return " and ".join(items) if len(items) < 3 else ", ".join(items[:-1]) + " and " + items[-1]


def judge_aim(sample: Sample, aim: dict | None, sure=95) -> Finding | None:
    """Did the change do what was asked for? `aim`: {measure: more | less}"""
    if not aim:
        return None
    (measure, want), = aim.items()
    a, b = sample.of(measure)
    d = (b - a) * (1 if want == "more" else -1)
    share = float((d[sample.draw].mean(1) > 0).mean())
    status = "met" if share * 100 >= sure else "broken" if share * 100 <= 100 - sure else "unsure"
    return Finding(measure, f"{want} {MEASURES[measure][0]}", status, a.mean(), b.mean(), share)
