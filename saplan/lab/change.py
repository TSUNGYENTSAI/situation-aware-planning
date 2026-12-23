"""A proposed change: a few lines written exactly as they would stand in rulebook.yaml.

    request: "what somebody asked for, in their own words"
    rules:                         # a known id replaces that line, a new id adds one
      - {id: walkway, cost: 1, level: efficiency, where: on_walkway, why: "..."}
    remove: [blind_corner]
    set: {patience: 3.0}           # everything in the rulebook that is not a rule
    aim: {close: less}             # what was asked for, as a measure from saplan/lab/measure.py
    facts: new_facts.py            # only if the rule needs a fact that does not exist yet
    adopted: true                  # the new rules stand in the rulebook by now: compare it with itself before that

The change is made to the text of the rulebook, so what is tested is the file you would get, comments included.
"""
from __future__ import annotations

import difflib
import re
import runpy
from dataclasses import dataclass
from pathlib import Path

import yaml

from ..rules import DEFAULT, Rulebook


@dataclass(frozen=True)
class Change:
    title: str
    request: str
    before: str                 # text of the current rulebook
    after: str                  # text of the proposed one
    ids: tuple = ()             # rules that are edited, added or removed
    aim: dict | None = None     # what was asked for: {measure: more | less}
    facts: str | None = None    # a Python file with additional facts

    def books(self, scene=None):
        """(current, proposed)"""
        if self.facts:
            runpy.run_path(self.facts)              # registers itself in saplan.facts
        extra = (scene or {}).get("rules")
        return tuple(Rulebook(yaml.safe_load(text), extra) for text in (self.before, self.after))

    def diff(self):
        """[(sign, line)] with sign one of ' ', '-', '+'. Neighbouring lines are kept for orientation."""
        lines = difflib.unified_diff(self.before.splitlines(), self.after.splitlines(), lineterm="", n=1)
        return [(line[0], line[1:]) for line in lines if line[:3] not in ("---", "+++") and line[0] != "@"]


def rule_line(text, rule_id):
    return next((n for n, line in enumerate(text.splitlines()) if re.match(rf"\s*- \{{id: {re.escape(rule_id)}\s*[,}}]", line)), None)


def load(path, rulebook=DEFAULT) -> Change:
    path = Path(path)
    source, before = path.read_text(), Path(rulebook).read_text()
    data, lines, ids = yaml.safe_load(source), before.splitlines(), []
    if data.get("adopted"):
        for rule in data["rules"]:
            del lines[rule_line("\n".join(lines), rule["id"])]
        before = "\n".join(lines) + "\n"
    for rule in data.get("rules", []):
        new = "  " + source.splitlines()[rule_line(source, rule["id"])].strip()
        at = rule_line("\n".join(lines), rule["id"])
        if at is None:                              # a new rule goes behind the one named in `after`, or to the end
            anchor = data.get("after") or yaml.safe_load("\n".join(lines))["rules"][-1]["id"]
            lines.insert(rule_line("\n".join(lines), anchor) + 1, new)
        else:
            lines[at] = new
        ids.append(rule["id"])
    for rule_id in data.get("remove", []):
        del lines[rule_line("\n".join(lines), rule_id)]
        ids.append(rule_id)
    for key, value in data.get("set", {}).items():
        at = next(n for n, line in enumerate(lines) if line.startswith(key + ":"))
        old = re.match(r"(\w+:\s*)(.*?)(\s*#.*)?$", lines[at])
        lines[at] = old[1] + yaml.safe_dump(value, default_flow_style=True).split("\n")[0] + (old[3] or "")
    facts = str(path.parent / data["facts"]) if data.get("facts") else None
    return Change(data["title"], data["request"], before, "\n".join(lines) + "\n", tuple(ids), data.get("aim"), facts)
