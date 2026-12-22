"""Turns a study into one self-contained page, or into a few lines for the terminal."""
from __future__ import annotations

import difflib
import inspect
import json
import math
import re
from collections import Counter
from html import escape
from pathlib import Path

from .. import facts, viz
from ..search import TICK
from ..world import World
from . import floor
from .days import FUTURE, SIDES, weigh
from .measure import BRAKE, MEASURES, REACT

LIGHT = {"page": "#f7f6f3", "card": viz.PAPER, "ink": viz.INK, "soft": "#5f5e5a", "faint": "#8f8f89", "line": "#dddcd6",
         "tint": "#e6f0fc", "old": viz.OTHER, "new": viz.EGO, "good": "#2b7a4b", "bad": "#c22f30", "warn": "#b0560f",
         "delbg": "#fbe3e2", "addbg": "#ddf0e3", "badbg": "#fbe9e7", "rack": viz.RACK, "bay": viz.BAY, "floor": viz.FLOOR,
         "main": viz.MAIN, "narrow": viz.NARROW, "junc": viz.JUNCTION, "walk": viz.WALK, "zebra": viz.PAPER, "station": viz.PAPER,
         "middle": "#b5b2a8", "thing": "#3b3a36", "person": viz.PERSON, "truck": viz.TRUCK}
DARK = {"page": "#141517", "card": "#1d1f22", "ink": "#ecebe8", "soft": "#a9a8a2", "faint": "#7c7b76", "line": "#36383c",
        "tint": "#1f3247", "old": "#c4c1b8", "new": "#5ba4f3", "good": "#58b57d", "bad": "#f0716f", "warn": "#e39a4c",
        "delbg": "#43262a", "addbg": "#1f3a2b", "badbg": "#33231f", "rack": "#4b4a47", "bay": "#575652", "floor": "#25272a",
        "main": "#2f3033", "narrow": "#22392f", "junc": "#393937", "walk": "#4a4020", "zebra": "#77766f", "station": "#8b8a84",
        "middle": "#55544f", "thing": "#d8d6cf", "person": "#ff7170", "truck": "#dba04a"}

ICON = {"good": '<path d="M4 12.5l5.2 5L20 6.5"/>', "bad": '<path d="M6 6l12 12M18 6L6 18"/>', "warn": '<path d="M8 8.6a4 4 0 1 1 5.6 3.7c-1.2.6-1.6 1.2-1.6 2.6M12 19v.1"/>',
        "soft": '<path d="M5 9h14M5 15h14"/>'}
VERDICT = {"accept": ("accept", "good", "Accept"), "reject": ("reject", "bad", "Reject"),
           "not decided": ("undecided", "warn", "Not decided yet"), "no effect": ("noeffect", "soft", "Changes nothing")}
STATE = {"met": ("good", "kept"), "broken": ("bad", "broken"), "unsure": ("warn", "not sure"), "old": ("warn", "broken today too")}
CARD = {"against": "The best case against it", "for": "The best case for it", "usual": "What usually happens"}


def icon(tone):
    return (f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" '
            f'style="--tone:var(--{tone})" aria-hidden="true">{ICON[tone]}</svg>')


def page(study) -> str:
    world = World(study["scene"])
    driven = "sample" in study
    parts = [_head(study), _diff(study["change"], study["books"]), _facts(study)]
    if driven and study["verdict"] != "no effect":
        parts += [_needs(study), _moments(study, world), _numbers(study)]
    parts += [_checks(study, world), _foot(study)]
    films = [[_only_near(film[side], box) for side in SIDES] for box, film in _boxes(study, world)] if driven else []
    return _html(study["change"].title, "A proposed change to the robot's rulebook", parts, {"films": films, "height": world.size[1]})


def _html(title, kicker, parts, data):
    fill = {"title": escape(title), "kicker": escape(kicker), "body": "\n".join(p for p in parts if p), "light": _vars(LIGHT), "dark": _vars(DARK),
            "data": json.dumps(data, separators=(",", ":")).replace("</", "<\\/")}
    html = Path(__file__).with_name("report.html").read_text()
    return re.sub(r"\{\{(\w+)\}\}", lambda m: fill[m[1]], html)


def _vars(colours):
    return "; ".join(f"--{k}: {v}" for k, v in colours.items())


# ---- what was proposed, and the verdict ------------------------------------------------------------------------------

def _head(study):
    css, tone, word = VERDICT[study["verdict"]]
    return (f'<h1>{escape(study["change"].title)}</h1><blockquote>“{escape(study["change"].request)}”</blockquote>'
            f'<div class="card verdict {css}"><span class="mark">{icon(tone)}</span><div><b>{word}</b><p>{escape(why(study))}</p></div></div>')


def why(study) -> str:
    if study["wrong"]:
        return "The line is not written correctly: " + "; ".join(study["wrong"]) + "."
    if study["lost"]:
        rules = {r for names in study["lost"].values() for r in names}
        cause = f" The cause is {_list(sorted(rules))}." if len(rules) == 1 else f" These rules cause it together: {_list(sorted(rules))}." if rules else ""
        return f"The robot could no longer serve {_list(study['lost'])}.{cause} Found by looking at the map, before driving a single metre."
    if study["verdict"] == "no effect":
        aim, sample = study["aim"], study["sample"]
        already = (f" There was nothing to change either: in {sample.hours:.1f} h of today's driving, “{MEASURES[aim.measure][0]}” did not happen once."
                   if aim and not aim.today and aim.say.startswith("less") else "")
        return f"{sample.n} days, each driven twice, and not one of them went differently. {_hint(study)}{already}".strip()
    return study["reason"]


def _hint(study):
    """Why a price may do nothing."""
    today, proposed = study["books"]
    for i in study["change"].ids:
        a, b = today.rules.get(i, {}), proposed.rules.get(i, {})
        if "cost" in a and "cost" in b and a["level"] == b["level"] and a["cost"] != b["cost"]:
            level = b["level"]
            rest = [r["id"] for r in proposed.rules.values() if r.get("level") == level and "cost" in r and r["id"] != i]
            return (f"Prices are only compared with prices on the same level, and higher levels always win. On “{level}” "
                    + (f"the only other price is {_list(rest)}." if rest else "there is no other price."))
    return ""


def _diff(change, books):
    rows, lines = [], change.diff()
    for n, (sign, line) in enumerate(lines):
        other = lines[n + 1] if sign == "-" and n + 1 < len(lines) and lines[n + 1][0] == "+" else \
            lines[n - 1] if sign == "+" and n and lines[n - 1][0] == "-" else None
        css = {" ": "ctx", "-": "del", "+": "add"}[sign]
        rows.append(f'<div class="{css}" data-sign="{sign if sign != "-" else "−"}">{_marked(line.strip(), other and other[1].strip())}</div>')
    today, proposed = books
    words = []
    for i in change.ids:
        a, b = (say(book.rules[i]) if i in book.rules else "no such rule" for book in (today, proposed))
        words += [("Today", a), ("Proposed", b)]
    dl = "".join(f"<dt>{k}</dt><dd>{escape(v)}</dd>" for k, v in words)
    return f'<div class="card diff">{"".join(rows)}</div><dl class="words">{dl}</dl>'


def _marked(line, other):
    """The line, with the words that differ from `other` marked."""
    if other is None:
        return escape(line)
    a, b = (re.findall(r"\s+|\"[^\"]*\"|[^\s,{}]+|[,{}]", x) for x in (line, other))
    a_words, b_words = ([w for w in x if not w.isspace()] for x in (a, b))
    same = {n for i, _, size in difflib.SequenceMatcher(None, a_words, b_words, False).get_matching_blocks() for n in range(i, i + size)}
    out, n = [], 0
    for w in a:
        if w.isspace():
            out.append(w)
            continue
        out.append(escape(w) if n in same or w in ",{}" else f"<mark>{escape(w)}</mark>")
        n += 1
    return "".join(out)


def kind(rule) -> str:
    words = []
    if rule.get("forbid"):
        words.append("no driving")
    if "limit" in rule:
        words.append("at most the speed of the zone" if rule["limit"] == "zone" else f"at most {rule['limit']} m/s")
    if "cost" in rule:
        words.append(f"costs {rule['cost']} ({rule['level']})")
    if rule.get("no_stop"):
        words.append("no stopping")
    return ", ".join(words)


def say(rule) -> str:
    return f"{kind(rule)} where “{rule['where'].replace('_', ' ')}” is true"


def _facts(study):
    if not study["change"].facts:
        return ""
    used = {study["books"][1].rules[i]["where"] for i in study["change"].ids if i in study["books"][1].rules}
    tables = (facts.STATIC, facts.MOVING, facts.PLACE)
    new = [t[w] for w in used for t in tables if w in t and t[w].__code__.co_filename.endswith(Path(study["change"].facts).name)]
    code = "\n\n".join(inspect.getsource(f).strip() for f in new)
    return code and (f'<p style="margin-top:16px">The rule needs a fact that did not exist yet. This is all of it, '
                     f'{len(code.splitlines())} lines; the engine stays as it is.</p><pre class="card fact">{escape(code)}</pre>')


# ---- requirements ----------------------------------------------------------------------------------------------------

def _needs(study):
    rows, aim, n = [], study["aim"], study["sample"].n
    if aim:
        tone, word = {"met": ("good", "done"), "broken": ("bad", "not done"), "unsure": ("warn", "not sure")}[aim.status]
        rows.append(_need(aim, tone, word, "Asked for: " + aim.say, ' class="asked"'))
    order = ("broken", "unsure", "old", "met")
    rows += [_need(f, *STATE[f.status], f.say) for f in sorted(study["findings"], key=lambda f: order.index(f.status))]
    return (f'<h2>Does it keep what we require?</h2><div class="card"><table class="needs"><thead><tr><th></th><th>Requirement</th><th class="n">Today</th>'
            f'<th class="n">With the change</th><th>How sure</th></tr></thead>{"".join(rows)}</table></div>'
            f'<p class="soft small" style="margin-top:8px">Both rulebooks drove the same {n} random days. “How sure” is the share of 4,000 '
            f'other draws of these days that would say the same; {study["wanted"]["sure"]} % is needed. No number of days can prove a “never”. '
            f'“Too late to stop”: when they come into view, they are closer than a loaded robot needs to brake ({REACT} s to react, {BRAKE} m/s²). The simulated '
            f'robot stops at once, so this need not end in a contact.</p>')


def _need(f, tone, word, text, css=""):
    unit, digits = MEASURES[f.measure][1], MEASURES[f.measure][3]
    note = escape(_how_sure(f)) if f.sure is None or f.status == "unsure" else f"<b>{_how_sure(f)}</b>"
    return (f'<tr{css}><td><span class="state">{icon(tone)}{word}</span></td><td>{escape(text)}</td><td class="n" data-label="today">{f.today:.{digits}f}</td>'
            f'<td class="n" data-label="with it">{f.proposed:.{digits}f} <span class="soft small">{unit}</span></td><td class="sure" data-label="{'how sure' if f.sure is not None else ''}">{note}</td></tr>')


def _how_sure(f):
    if f.sure is None:
        return f.note
    if f.status == "unsure":
        return f"kept in {_percent(f.sure)}" + (f"; {f.note}" if f.note else "")
    return _percent(1 - f.sure if f.status == "broken" else f.sure)


def _percent(share):
    return "over 99 %" if share > .995 else "under 1 %" if share < .005 else f"{share:.0%}".replace("%", " %")


# ---- moments ---------------------------------------------------------------------------------------------------------

def _moments(study, world):
    if not study["moments"]:
        return ""
    followed = [m.change["metres"] for m in study["moments"] if m.change]
    behind, ahead = sum(v < -1 for v in followed), sum(v > 1 for v in followed)
    same = len(followed) - behind - ahead
    share = study["differed"] / study["asked"]
    bar = "".join(f'<i class="{c}" style="flex:{v}"></i>' for c, v in (("behind", behind), ("same", same), ("ahead", ahead)) if v)
    legend = "".join(f'<li><i class="{c}"></i>{v} × {t}</li>' for c, v, t in (
        ("behind", behind, "further behind with the change"), ("same", same, "within a metre of each other"), ("ahead", ahead, "further ahead with the change")))
    text = (f'<h2>Where they choose differently</h2><p>On {min(study["sample"].n, study["wanted"]["days"]["examined"])} of the days both rulebooks were asked in every situation what they would do. They disagreed in {study["differed"]:,} of '
            f'{study["asked"]:,} decisions ({_percent(share)}), at {len(study["moments"])} separate moments. For {len(followed)} of these, '
            f'the ones after which something went wrong or the plans led furthest apart, the world was copied and both were allowed to drive on for half a minute:</p><div class="split">{bar}</div><ul class="legend">{legend}</ul>')
    text += "".join(_one_by_one(study, f) for f in study["findings"] if f.status == "broken")
    cards = [_card(n, name, m, film, box, study, world) for n, ((name, m, film), (box, _)) in enumerate(zip(study["cards"], _boxes(study, world)))]
    text += (f'<p style="margin-top:22px">{_number(len(cards))} of them, found automatically. Both sides start from the same second of the same day. '
             f'The picture opens where somebody is seen too late, or where the two are clearly apart; Play starts at the second they share. '
             f'The highlighted rules shape the plan at the moment shown: without them it would be a different one.</p>')
    return text + _keys(any(p["late"] for _, _, film in study["cards"] for side in SIDES for p in film[side]["people"].values())) + "".join(cards) + f'<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><g id="floor">{floor.svg(world)}</g></defs></svg>'


BEHIND = {"late": "late", "held_up": "held", "in_the_way": "in_the_way", "brisk_close": "brisk_close", "contacts": "contact", "bumps": "bump"}


def _one_by_one(study, f):
    """Does the broken requirement already show in single decisions, each compared with its own twin?"""
    changes = [m.change[BEHIND[f.measure]] for m in study["moments"] if m.change] if f.measure in BEHIND else []
    worse, better = sum(v > 0 for v in changes), sum(v < 0 for v in changes)
    times = lambda n: "never" if not n else "once" if n == 1 else f"{n} times"
    return f"<p>“{MEASURES[f.measure][0].capitalize()}”: that one choice made it worse {times(worse)} and better {times(better)}.</p>" if worse + better else ""


def _number(n):
    return ("No", "One", "Two", "Three")[n]


def _keys(late):
    robot = '<svg viewBox="0 0 26 14"><path d="M8 7H25" stroke="var(--{0})" stroke-width="3" stroke-linecap="round" stroke-dasharray="7 4.5 .1 4"/><circle cx="7" cy="7" r="6" fill="var(--{0})"/></svg>'
    dot = '<svg viewBox="0 0 26 14"><circle cx="13" cy="7" r="5.5" fill="var(--{})"/></svg>'
    square = '<svg viewBox="0 0 26 14"><rect x="7" y="1.5" width="11" height="11" rx="1.5" fill="var(--{})"/></svg>'
    ghost = '<svg viewBox="0 0 26 14"><circle cx="13" cy="7" r="5.3" fill="none" stroke="var(--soft)" stroke-width="1.6" stroke-dasharray="2.6 2"/></svg>'
    ring = '<svg viewBox="0 0 26 14"><circle cx="13" cy="7" r="5.8" fill="none" stroke="var(--bad)" stroke-width="1.8"/><circle cx="13" cy="7" r="2.8" fill="var(--person)"/></svg>'
    items = ((robot.format("old"), "robot today: line reserved, dots expected"), (robot.format("new"), "robot with the change"), (ghost, "where the other one is"), (dot.format("person"), "person"),
             *([(ring, "seen too late to stop")] if late else []), (square.format("truck"), "forklift"), (square.format("thing"), "thing on the floor (outline: not seen yet)"), (square.format("walk"), "walkway"), (square.format("narrow"), "one-lane aisle"))
    return '<ul class="legend keys small">' + "".join(f"<li>{s}{t}</li>" for s, t in items) + "</ul>"


def _boxes(study, world):
    """[(crop, film)] for every card: just enough of the floor to see what both futures do."""
    w, h = world.size
    for _, _, film in study["cards"]:
        spots = [p for side in SIDES for p in film[side]["robot"]]
        (x0, x1), (y0, y1) = ((min(v) - 3, max(v) + 3) for v in (list(zip(*spots))[0], list(zip(*spots))[1]))
        wide = max(x1 - x0, 1.35 * (y1 - y0), 13.5)
        high = wide / 1.35
        x = min(max((x0 + x1 - wide) / 2, -.5), w - .5 - wide) if wide < w else -.5
        y = min(max((y0 + y1 - high) / 2, -.5), h - .5 - high) if high < h else -.5
        yield (x, y, min(wide, w), min(high, h)), film


def _only_near(film, box):
    x, y, w, h = box
    near = [p for p in film["people"].values() if any(x - 1 < a < x + w + 1 and y - 1 < b < y + h + 1 for a, b in p["at"])]
    return {"people": near, **{k: film[k] for k in ("robot", "plan", "boxes", "why", "goal")}}


def _card(n, name, m, film, box, study, world):
    x, y, w, h = box
    view = f"{x:.2f} {world.size[1] - 1 - y - h:.2f} {w:.2f} {h:.2f}"
    sides = []
    for side, book, title in zip(SIDES, study["books"], ("Today", "With the change")):
        active = {r for s in SIDES for why in film[s]["why"] for r in why} | set(study["change"].ids)
        rules = "".join(f'<li data-rule="{r["id"]}"{" class=changed" if r["id"] in study["change"].ids else ""}><span>{escape(r["why"])}</span>'
                        f'<span class="kind">{escape(kind(r))}</span></li>' for r in book.rules.values() if r["id"] in active)
        sides.append(f'<div class="side {side}"><h4>{title}</h4><p>{escape(told(film, side))}</p><svg class="map" viewBox="{view}" role="img" '
                     f'aria-label="{title}: {escape(told(film, side), True)}"><use href="#floor"/><g class="live"></g></svg><ul class="rules" data-title="{title}">{rules}</ul></div>')
    last = len(film["today"]["robot"]) - 1
    minutes = f"{int(m.t * TICK // 60)}:{m.t * TICK % 60:04.1f}"
    return (f'<section class="card moment"><span class="soft small where">day {m.seed + 1}, {minutes}</span><h3>{CARD[name]}</h3><p>{escape(effect(m, study["weights"]))}</p>'
            f'<div class="pair">{"".join(sides)}</div><div class="play"><button type="button">Play</button>'
            f'<input type="range" min="0" max="{last}" step="any" value="0" aria-label="Seconds after the decision"><output>0.0 s later</output></div>'
            f'</section>')


def effect(m, weights=()) -> str:
    """What the one different choice led to within half a minute, the most notable things first."""
    def words(k, v):
        more, n = ("more" if v > 0 else "less"), abs(v)
        return {"metres": f"the robot is {n:.0f} m further {'ahead' if v > 0 else 'behind'}",
                "waiting": f"it stood still {n:.1f} s {'longer' if v > 0 else 'less'}",
                "held": f"people waited {n:.1f} s {'longer' if v > 0 else 'less'} for it",
                "close": f"it drove {n:.1f} s {more} within half a metre of somebody",
                "brisk_close": f"it drove {n:.1f} s {more} close to somebody at speed",
                "in_the_way": f"it blocked a junction or crossing {n:.1f} s {'longer' if v > 0 else 'less'}",
                "contact": "it touched somebody while moving" if v > 0 else "it did not touch somebody, as it does today",
                "bump": "it ran into a thing" if v > 0 else "it did not run into a thing, as it does today",
                "late": "it came upon somebody too late to stop" if v > 0 else "it avoided coming upon somebody too late to stop",
                "wrong_side": f"it drove {n:.1f} s {more} on the wrong side", "walkway": f"it drove {n:.1f} s {more} on the walkway"}[k]
    top = [k for k, v in weigh(m, weights) if abs(v) >= .1][:3]
    if not top:
        return "They choose differently, but half a minute later there is no difference worth mentioning."
    return f"After {FUTURE * TICK:.0f} s with the change, compared with today: {_list([words(k, m.change[k]) for k in top])}."


def told(film, side) -> str:
    """What one side does, read off its track."""
    mine, seconds = film[side], len(film[side]["plan"]) * TICK
    path = [p[:2] for p in mine["robot"]]
    first = sum(map(math.dist, path[:20], path[1:21])) / 5
    sum_up, starts = mine["told"], mine["starts"]
    if starts is None:
        out = "Stands still the whole time"
    elif starts >= 1:
        out = f"Stands still for {starts:.1f} s, then drives on"
    else:
        out = (f"Drives on at about {first:.1f} m/s" if first >= .35 else "Hardly moves at first") + (f", later stands still for {sum_up['waiting']:.1f} s" if sum_up["waiting"] >= 1.5 else "")
    other = [p[:2] for p in film[SIDES[side == SIDES[0]]]["robot"]]
    if side == SIDES[1] and max(min(math.dist(p, q) for q in other) for p in path) > 1.6 and starts is not None:
        out += ", and takes a different way"
    out += ", and comes upon somebody too late to stop" if sum_up["late"] else ""
    using = [f"{text} for {sum_up[k]:.1f} s" for k, text in (("wrong_side", "the oncoming lane"), ("walkway", "the walkway")) if sum_up[k] >= 1]
    out += f". Uses {_list(using)}" if using else ""
    metres = sum_up["metres"]
    return out + (f". After {seconds:.0f} s it is {metres:.0f} m closer to its goal." if metres > .5 else f". After {seconds:.0f} s it is no closer to its goal.")


# ---- numbers ---------------------------------------------------------------------------------------------------------

def _numbers(study):
    sample, rows = study["sample"], []
    margins = {r["measure"]: r["worse_by"] for r in study["wanted"]["requirements"] if "worse_by" in r}
    for k, (name, unit, better, digits) in MEASURES.items():
        a, b = sample.of(k)
        if not (a.any() or b.any()) or k in ("contacts", "bumps"):
            continue
        margin = margins.get(k)
        if margin is not None:
            margin = a.mean() * float(margin.rstrip("%")) / 100 if str(margin).endswith("%") else float(margin)
        mean, low, high = sample.interval(k)
        sign = 1 if better == "more" else -1
        rows.append(f'<tr><td>{name}<br><span class="soft small">{unit}</span></td><td class="n" data-label="today">{a.mean():.{digits}f}</td>'
                    f'<td class="n" data-label="with it">{b.mean():.{digits}f}</td><td>{_strip(a, b, sign, margin, digits, sorted((sign * low, sign * high)))}</td>'
                    f'<td class="n sure">{_signed(mean, digits)}<br>{_signed(low, digits)} to {_signed(high, digits)}</td></tr>')
    each = "Each dot is one day" if sample.n <= MANY else "The higher a column, the more days"
    return (f'<h2>What changed, day by day</h2><p class="soft">{each}: how much better (right) or worse (left) it went with the change. The big dot is the '
            f'average, with how far it could be off. The red area is further than the requirements allow.</p><div class="card"><table class="numbers"><thead><tr><th>Measure</th>'
            f'<th class="n">Today</th><th class="n">With it</th><th><span class="ends"><span>← worse</span><span>better →</span></span></th><th class="n">Difference</th></tr></thead>{"".join(rows)}</table></div>')


def _signed(v, digits):
    return f"{0:.{digits}f}" if abs(v) < .5 * 10 ** -digits else f"{v:+.{digits}f}".replace("-", "−")


MANY = 80                       # more days than this are drawn as columns


def _strip(a, b, sign, margin, digits, span):
    """One dot per day, or columns if there are many; better to the right. The average and its uncertainty on top, what the requirements forbid in red."""
    d = sign * (b - a)
    reach = max(abs(d).max(), (margin or 0) * 1.3, 1e-9) * 1.04
    x = lambda v: 160 + 150 * v / reach
    boxes, taken = "", {}
    if margin is not None:
        boxes = f'<rect class="bad" x="4" y="2" width="{x(-margin) - 4:.1f}" height="36"/><line class="edge" x1="{x(-margin):.1f}" x2="{x(-margin):.1f}" y1="2" y2="38"/>'
    dots, level = [], 20
    if len(d) > MANY:
        level, columns = 35, Counter(round(x(v) / 6) for v in d)
        dots = [f'<rect class="day" x="{6 * slot - 2.5:.1f}" y="{30 - 27 * k / max(columns.values()):.1f}" width="5" height="{27 * k / max(columns.values()):.1f}">'
                f'<title>{k} day{"s" * (k > 1)}</title></rect>' for slot, k in columns.items()]
    for n in sorted(range(len(d)), key=lambda n: abs(d[n])) if len(d) <= MANY else ():
        slot = round(x(d[n]) / 6)
        up = taken[slot] = taken.get(slot, -1) + 1
        y = 20 + (up + 1) // 2 * 5.2 * (-1) ** up if up < 7 else 20
        dots.append(f'<circle class="day" cx="{x(d[n]):.1f}" cy="{y:.1f}" r="3"><title>day {n + 1}: {a[n]:.{digits}f} today, {b[n]:.{digits}f} with the change</title></circle>')
    low, high = span
    return (f'<svg class="strip" viewBox="0 0 320 40">{boxes}<line class="zero" x1="160" x2="160" y1="2" y2="38"/>{"".join(dots)}'
            f'<line class="span" x1="{x(low):.1f}" x2="{x(high):.1f}" y1="{level}" y2="{level}"/><circle class="mean" cx="{x(d.mean()):.1f}" cy="{level}" r="{5 if level == 20 else 4}"/></svg>')


# ---- the rulebook itself ---------------------------------------------------------------------------------------------

def _checks(study, world):
    items = [("bad", w) for w in study["wrong"]] or [("good", "Every fact, level and tie-breaker that is named exists.")]
    extra = ""
    if study["lost"]:
        items += [("bad", f"{name} cannot be served any more" + (f", because of {_list(rules)}." if rules else ".")) for name, rules in study["lost"].items()]
        w, h = world.size
        extra = f'<svg class="map" style="margin-top:14px" viewBox="-.5 -.5 {w} {h}" role="img" aria-label="The stations that are lost">{floor.svg(world, study["lost"])}</svg>'
    elif not study["wrong"]:
        items.append(("good", f"All {len(world.stations)} stations can still be reached and left, and the robot may stand there."))
    if "alive" in study:
        today, proposed = study["books"]
        silent = {side: [i for i in book.rules if not study["alive"][side][i]] for side, book in zip(SIDES, study["books"])}
        lately = [i for i in silent["proposed"] if study["alive"]["today"][i] >= 5]
        if lately:
            items.append(("warn", f"With the change, {_list(lately)} had nothing left to decide on the two days looked at: other rules got there first. Still needed?"))
        if silent["today"]:
            items.append(("soft", f"Never applied on the two days looked at, so nothing was learned about: {_list(silent['today'])}."))
        if not lately and not silent["today"]:
            items.append(("good", "Every rule applied at least once on the two days looked at."))
    return f'<h2>Is the rulebook in order?</h2><ul class="checks">{"".join(f"<li>{icon(t)}{escape(x)}</li>" for t, x in items)}</ul>{extra}'


def _foot(study):
    plan = study["wanted"]["days"]
    if "sample" not in study:
        return '<footer class="soft small"><p>No day was driven: a rulebook that cannot do the job is not worth the time.</p></footer>'
    s = study["sample"]
    which = f" (numbers {study['first']} to {study['first'] + s.n - 1})" if study.get("first") else ""
    return (f'<footer class="soft small"><p>{s.n} random days{which} of {plan["seconds"] / 60:.0f} minutes, each driven once under either rulebook with the same people, '
            f'forklifts, errands and things left on the floor: {s.hours:.1f} h of driving each. {study["seconds"]:.0f} s of computing.</p>'
            f'<p>This is a simulation. Its robot stops at once and its people follow simple habits, so it can show that a change is bad, or that it does '
            f'nothing. Before a change that passes here reaches a real floor, it still needs to be tried there.</p></footer>')


def _list(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def text(study) -> str:
    """The short version for the terminal."""
    change = study["change"]
    out = [change.title, f'  "{change.request}"', *(f"  {s} {line.strip()}" for s, line in change.diff() if s != " "), "",
           f"{VERDICT[study['verdict']][2].upper()}. {why(study)}"]
    aim = study.get("aim")
    if study["verdict"] == "no effect":
        return "\n".join(out)
    rows = [(aim, "done" if aim.status == "met" else "not done" if aim.status == "broken" else "not sure", "Asked for: " + aim.say)] if aim else []
    for f, state, say in rows + [(f, STATE[f.status][1], f.say) for f in study.get("findings", [])]:
        _, unit, _, digits = MEASURES[f.measure]
        out.append(f"  {state:9s} {say:62s} {f.today:7.{digits}f} -> {f.proposed:7.{digits}f} {unit:14s} {_how_sure(f)}".rstrip())
    return "\n".join(out)


# ---- the rulebook on its own -----------------------------------------------------------------------------------------

def _weight(survey, i):
    """(tone, words): what the lab can say about one rule."""
    book, shapes, among = survey["book"], survey["shapes"].get(i), survey["among"].get(i)
    if shapes is None:
        return "good", "the engine itself needs it"
    found = survey["without"][i] if survey["without"] else []
    broken = [f for f in found if f.status == "broken"]
    if broken:
        return "good", "load-bearing: " + _list([_loss(f) for f in broken])
    robots = f"{_percent(among)} of decisions in {Path(survey['wanted']['robots']).stem.replace('_', ' ')}"
    if shapes and not found:
        return "good", "shapes what it does"
    if shapes or any(f.today != f.proposed for f in found):         # the days may differ where the sample of decisions shows nothing
        return "soft", "makes a difference, but nothing on the list breaks without it" + (f"; between robots it shapes {robots}" if among else "")
    if among:
        return "good", f"only matters between robots: {robots}"
    return "warn", f"changed nothing: none of the {survey['asked']} decisions looked at, " + (f"none of the {survey['days']} days, " if found else "") + "nothing between robots"


def _loss(f):
    name, _, _, digits = MEASURES[f.measure]
    return f"{name} {f.today:.{digits}f} → {f.proposed:.{digits}f}"


def rulebook_page(survey) -> str:
    world, book = World(survey["scene"]), survey["book"]
    items = [("bad", w) for w in survey["wrong"]] or [("good", "Every fact, level and tie-breaker that is named exists.")]
    items += [("bad", f"{name} cannot be served, because of {_list(rules) or 'several rules at once'}.") for name, rules in survey["lost"].items()] or \
        ([] if survey["wrong"] else [("good", f"All {len(world.stations)} stations can be reached and left, and the robot may stand there.")])
    parts = [f'<h1>Is the rulebook in order?</h1><ul class="checks">{"".join(f"<li>{icon(t)}{escape(x)}</li>" for t, x in items)}</ul>']
    if "shapes" in survey:
        top, rows = max(survey["shapes"].values()) or 1, []
        for i, rule in book.rules.items():
            tone, words = _weight(survey, i)
            share = survey["shapes"].get(i)
            bar = "" if share is None else f'<div class="share"><i style="width:{70 * share / top:.1f}%"></i><span>{_percent(share) if share else "none"}</span></div>'
            rows.append(f'<tr><td>{escape(rule["why"])}<br><span class="soft small">{i}: {escape(kind(rule))}</span></td><td>{bar}</td>'
                        f'<td><span class="state plain">{icon(tone)}<span>{escape(words)}</span></span></td></tr>')
        how = (f"“Without it”: {survey['days']} random days ({survey['hours']:.1f} h) were driven once more with this one rule left out, and judged by the "
               f"requirements in proposals/requirements.yaml." if survey["without"] else "")
        parts.append(f'<h2>Which rules matter?</h2><p>At {survey["asked"]:,} moments the robot was asked what it would do without each rule. A rule matters '
                     f'where the answer leads somewhere else, by half a metre or more. {how}</p><div class="card"><table class="weights"><thead><tr><th>Rule</th>'
                     f'<th>Decisions it changes</th><th>{"Without it" if survey["without"] else "What that means"}</th></tr></thead>{"".join(rows)}</table></div>')
    parts.append(f'<footer class="soft small"><p>{survey["seconds"]:.0f} s of computing.</p></footer>')
    return _html("Is the rulebook in order?", "The robot's rulebook, as it is today", parts, {"films": [], "height": 0})


def rulebook_text(survey) -> str:
    out = [*survey["wrong"], *(f"{name} cannot be served, because of {_list(rules)}" for name, rules in survey["lost"].items())] or \
        ["Every fact exists and every station can be served."]
    for i in survey["book"].rules if "shapes" in survey else ():
        share = survey["shapes"].get(i)
        out.append(f"  {i:22s} {'' if share is None else f'{share:.0%}':>5s}  {_weight(survey, i)[1]}")
    return "\n".join(out)
