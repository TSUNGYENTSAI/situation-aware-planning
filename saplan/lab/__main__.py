"""python -m saplan.lab proposals/walkway-price.yaml     try a change to the rulebook on random days, write a report
python -m saplan.lab check                            is the rulebook in order, and which rules shape what the robot does?
python -m saplan.lab check --take-out                 the same, and what breaks when each rule is left out (a few minutes)"""
from __future__ import annotations

import argparse
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import yaml

from ..rules import DEFAULT, Rulebook
from ..search import TICK
from ..world import load_scene
from . import change, check, days, verdict
from .measure import MEASURES

WORKERS = 3
_desk = {}                      # what one worker process keeps between days


def _sit_down(proposal, scene):
    _desk.update(scene=scene, driver=days.drivers(proposal.books(scene)))


def _day(job):
    seed, side, ticks, ask = job
    return days.day(_desk["scene"], seed, ticks, _desk["driver"], side, ask)


def _alive(job):
    seed, side, ticks = job
    return check.alive(_desk["driver"][side], _desk["scene"], seed, ticks)


def _replay(moment):
    return days.replay(_desk["scene"], _desk["driver"], moment)


def _shape(job):
    path, seed, ticks, every = job
    scene = load_scene(path)
    return check.influence(days.Driver(_desk["driver"]["today"].book), scene, seed, ticks, every)


def _without(job):
    rule, seed, ticks = job
    if rule and rule not in _desk:
        data = _desk["driver"]["today"].book.data
        _desk[rule] = days.drivers((Rulebook(data), Rulebook({**data, "rules": [r for r in data["rules"] if r["id"] != rule]})))["proposed"]
    driver = _desk[rule] if rule else _desk["driver"]["today"]
    return days.day(_desk["scene"], seed, ticks, {"today": driver, "proposed": driver}, "today", ask=False)


def survey(rulebook: change.Change, wanted: dict, take_out=False, number=None, workers=WORKERS) -> dict:
    """The rulebook on its own: is it in order, how often does each rule matter, what breaks without it?"""
    begin, plan = time.perf_counter(), wanted["days"]
    scene, ticks = load_scene(plan["scene"]), round(plan["seconds"] / TICK)
    book = rulebook.books(scene)[0]
    out = {"book": book, "scene": scene, "wrong": check.wording(book.data), "wanted": wanted, "without": None}
    out["lost"] = {} if out["wrong"] else check.unserved(book, scene)
    if out["wrong"] or out["lost"]:
        return {**out, "seconds": time.perf_counter() - begin}
    ids = [i for i in book.rules if i not in check.FIXED]
    seeds = range(number or plan["number"])
    with ProcessPoolExecutor(workers, initializer=_sit_down, initargs=(rulebook, scene)) as pool:
        *alone, among = pool.map(_shape, [(plan["scene"], seed, ticks, 8) for seed in range(4)] + [(wanted["robots"], 0, 150, 2)])
        out["asked"] = sum(asked for asked, _ in alone)
        out["shapes"] = {i: sum(counts[i] for _, counts in alone) / out["asked"] for i in ids}
        out["among"] = {i: among[1][i] / among[0] for i in ids}
        if take_out:
            driven = list(pool.map(_without, [(rule, seed, ticks) for rule in [None, *ids] for seed in seeds]))
            rows = {rule: driven[n * len(seeds):(n + 1) * len(seeds)] for n, rule in enumerate([None, *ids])}
            samples = {i: verdict.Sample(rows[None], rows[i]) for i in ids}
            out["without"] = {i: [verdict.judge(s, r, wanted["sure"]) for r in wanted["requirements"]] for i, s in samples.items()}
            out["days"], out["hours"] = len(seeds), samples[ids[0]].hours
    return {**out, "seconds": time.perf_counter() - begin}


def study(proposal: change.Change, wanted: dict, number=None, workers=WORKERS) -> dict:
    """Everything the report shows, as plain data."""
    begin, plan = time.perf_counter(), wanted["days"]
    scene, ticks = load_scene(plan["scene"]), round(plan["seconds"] / TICK)
    today, proposed = proposal.books(scene)
    wrong = check.wording(proposed.data)
    lost = {} if wrong else check.unserved(proposed, scene)
    out = {"change": proposal, "scene": scene, "books": (today, proposed), "wrong": wrong, "lost": lost, "wanted": wanted}
    if wrong or lost:
        return {**out, "verdict": "reject", "reason": "", "seconds": time.perf_counter() - begin}
    seeds = range(number or plan["number"])
    with ProcessPoolExecutor(workers, initializer=_sit_down, initargs=(proposal, scene)) as pool:
        driven = list(pool.map(_day, [(seed, side, ticks, seed < plan["examined"]) for seed in seeds for side in days.SIDES]))
        alive = list(pool.map(_alive, [(seed, side, ticks) for seed in list(seeds)[:2] for side in days.SIDES]))
        moments = [m for d in driven for m in d.pop("moments")]
        sample, sure = verdict.Sample(driven[::2], driven[1::2]), wanted["sure"]
        findings = [verdict.judge(sample, r, sure) for r in wanted["requirements"]]
        aim = verdict.judge_aim(sample, proposal.aim, sure)
        changed = any(d["differed"] for d in driven) or any(sample.of(k)[0].tolist() != sample.of(k)[1].tolist() for k in MEASURES)
        said, reason = verdict.decide(findings, aim, changed, sure)
        weights = {f.measure for f in findings if f.status == "broken"} | set(proposal.aim or ())
        chosen = days.telling(moments, weights)
        films = list(pool.map(_replay, [m for _, m in chosen]))
    return {**out, "verdict": said, "reason": reason, "sample": sample, "findings": findings, "aim": aim, "moments": moments,
            "cards": [(kind, m, film) for (kind, m), film in zip(chosen, films)],
            "asked": sum(d["asked"] for d in driven), "differed": sum(d["differed"] for d in driven),
            "alive": {side: sum(alive[i::2], start=Counter()) for i, side in enumerate(days.SIDES)}, "seconds": time.perf_counter() - begin}


def main():
    from . import report
    ask = argparse.ArgumentParser(prog="python -m saplan.lab", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("proposal", help="a YAML file with the change, or the word check")
    ask.add_argument("-o", "--out", help="where to write the page (default: out/<name>.html)")
    ask.add_argument("--days", type=int, help="how many random days (default: what the requirements file says)")
    ask.add_argument("--take-out", action="store_true", help="with check: leave out each rule in turn")
    ask.add_argument("--requirements", default="proposals/requirements.yaml")
    args = ask.parse_args()
    wanted, path = yaml.safe_load(Path(args.requirements).read_text()), Path(args.proposal)
    if args.proposal == "check":
        text = DEFAULT.read_text()
        result = survey(change.Change("The rulebook", "", text, text), wanted, args.take_out, args.days)
        page, words = report.rulebook_page(result), report.rulebook_text(result)
    else:
        result = study(change.load(path), wanted, args.days)
        page, words = report.page(result), report.text(result)
    out = Path(args.out or f"out/{path.stem}.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    print(f"{words}\n\n{out}  ({result['seconds']:.0f} s)")


if __name__ == "__main__":
    main()
