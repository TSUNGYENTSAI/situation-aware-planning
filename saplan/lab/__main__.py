"""python -m saplan.lab proposals/walkway-price.yaml [-o report.html]     try a change to the rulebook, write a report
python -m saplan.lab check                                               look at the rulebook as it is"""
from __future__ import annotations

import argparse
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import yaml

from ..search import TICK
from ..world import load_scene
from . import change, check, days, verdict

WORKERS = 3
_desk = {}                      # what one worker process keeps between days


def _sit_down(proposal, scene):
    _desk.update(scene=scene, driver=days.drivers(proposal.books(scene)))


def _day(job):
    seed, side, ticks = job
    return days.day(_desk["scene"], seed, ticks, _desk["driver"], side)


def _alive(job):
    seed, side, ticks = job
    return check.alive(_desk["driver"][side], _desk["scene"], seed, ticks)


def _replay(moment):
    return days.replay(_desk["scene"], _desk["driver"], moment)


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
        driven = list(pool.map(_day, [(seed, side, ticks) for seed in seeds for side in days.SIDES]))
        alive = list(pool.map(_alive, [(seed, side, ticks) for seed in list(seeds)[:3] for side in days.SIDES]))
        moments = [m for d in driven for m in d.pop("moments")]
        sample, sure = verdict.Sample(driven[::2], driven[1::2]), wanted["sure"]
        findings = [verdict.judge(sample, r, sure) for r in wanted["requirements"]]
        aim = verdict.judge_aim(sample, proposal.aim, sure)
        said, reason = verdict.decide(findings, aim, sum(d["differed"] for d in driven), sure)
        weights = {f.measure for f in findings if f.status == "broken"} | set(proposal.aim or ())
        chosen = days.telling(moments, weights)
        films = list(pool.map(_replay, [m for _, m in chosen]))
    return {**out, "verdict": said, "reason": reason, "sample": sample, "findings": findings, "aim": aim, "moments": moments,
            "cards": [(kind, m, film) for (kind, m), film in zip(chosen, films)],
            "asked": sum(d["asked"] for d in driven), "differed": sum(d["differed"] for d in driven),
            "alive": {side: set().union(*alive[i::2]) for i, side in enumerate(days.SIDES)}, "seconds": time.perf_counter() - begin}


def main():
    from . import report
    ask = argparse.ArgumentParser(prog="python -m saplan.lab", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("proposal")
    ask.add_argument("-o", "--out")
    ask.add_argument("--days", type=int, help="how many random days (default: what requirements.yaml says)")
    ask.add_argument("--requirements", default="proposals/requirements.yaml")
    args = ask.parse_args()
    wanted = yaml.safe_load(Path(args.requirements).read_text())
    path = Path(args.proposal)
    result = study(change.load(path), wanted, args.days)
    out = Path(args.out or f"out/{path.stem}.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.page(result))
    print(report.text(result), f"\n{out}  ({result['seconds']:.0f} s)")


if __name__ == "__main__":
    main()
