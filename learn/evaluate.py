"""Same scenes, same seeds, same dice for everybody, judged by the same rulebook. Writes learn/results.json.

    python -m learn.evaluate 40              40 unseen seeds per case and driver, 240 s each (about 10 minutes);
                                             fills in what is missing, so delete results.json to start again
    python -m learn.evaluate audit 200       200 more seeds, only to count contacts: they are rare (about 15 minutes)
    python -m learn.evaluate time            time per decision, in one process
    python -m learn.evaluate table           prints the results again
"""
from __future__ import annotations

import json
import random
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from saplan.rules import Rulebook
from saplan.sim import plan_by_search
from saplan.world import load_scene

from .collect import DATA
from .drivers import MOVES, PACES, Driver, build, rules
from .judge import Judged, verdict
from .model import driver
from .observe import floor_distance

RESULTS = Path(__file__).with_name("results.json")
SEEN, NEW = "scenes/shared_warehouse.yaml", "learn/scenes/new_building.yaml"
SECONDS = 240
#        case                       scene, changes to the scene,           changes to the rulebook
CASES = {"known building":         (SEEN, {}, {}),
         "new building":           (NEW, {}, {}),
         "twice the people":       (SEEN, {"walkers": 20, "forklifts": 5}, {}),
         "new rule: forbid":       (SEEN, {}, {"travel_direction.forbid": True}),          # never against the lane
         "new rule: limit":        (SEEN, {}, {"slow_near_people.limit": 0.4}),            # slower near people
         "new rule: price":        (SEEN, {}, {"travel_direction.level": "courtesy"})}     # rather go round than borrow
LINES = {case: edits for case, (_, _, edits) in CASES.items() if edits}


def by_satnav(sim, r):
    """No learning at all: always the move over floor that gets closest to the goal, at full speed."""
    far = floor_distance(sim.world, r.goal)
    steps = {m: build(r.cell, r.heading, 0, m, PACES[-1]) for m in range(len(MOVES))}

    def order(m):
        return any(c not in sim.world.places for c in steps[m].cells), far.get(steps[m].b, 1e9), steps[m].t1
    return [(m, PACES[-1]) for m in sorted(steps, key=order)]


def by_dice(sim, r):
    rng = random.Random(f"{sim.now} {sim.seed}")
    return [(m, PACES[-1]) for m in rng.sample(range(len(MOVES)), len(MOVES))]


def trained(path, guarded=False):
    """Weights that are not in the repo: `python -m learn.train` and `python -m learn.train without_satnav` make them."""
    return lambda: driver(guarded, DATA / path)


DRIVERS = {"rules": lambda: rules, "network": driver, "network + guard": lambda: driver(guarded=True)}
CONTROLS = {"satnav": lambda: Driver(by_satnav), "satnav + guard": lambda: Driver(by_satnav, True), "dice + guard": lambda: Driver(by_dice, True),
            "network, no protective stop": driver, "network, before DAgger": trained("round0.pt"),
            "network, no satnav": trained("without_satnav.pt"), "network, no satnav + guard": trained("without_satnav.pt", True)}


OLD_RULES = [case for case in CASES if case not in LINES]
PLAN = [(case, DRIVERS) for case in CASES] + [("known building", CONTROLS), ("new building", ["network, no satnav", "network, no satnav + guard"])]


def simulate(case, who, seed, seconds=SECONDS, **kw):
    path, changes, edits = CASES[case]
    scene = dict(load_scene(path), **changes)
    lines = {name: (Rulebook(overrides=new), next(iter(new)).split(".")[0]) for name, new in LINES.items()}
    sim = Judged(scene, Rulebook(overrides=edits), seed, planner={**DRIVERS, **CONTROLS}[who](), lines=lines,
                 reflex="no protective stop" not in who, **kw)
    sim.run(seconds)
    return sim


def one(args):
    case, who, seed = args
    sim = simulate(case, who, seed)
    row = {"case": case, "driver": who, "seed": seed, **verdict(sim)}
    if isinstance(sim.planner, Driver):
        log, guarded = sim.planner.log, sim.planner.guarded
        row["decisions"] = len(log)
        row["overruled"] = dict(Counter(why for *_, why in log if why and guarded))        # by which rule
        row["slowed"] = sum(b.limit < a.limit and (a.b, a.heading) == (b.b, b.heading) for _, a, b, _ in log)
        row["bumps"] = sum(why == "floor_only" for *_, why in log if not guarded)          # wanted to drive into a rack
        row["wrong steps"] += row["bumps"]
    return row


def evaluate(seeds, done=(), workers=3):
    """Everybody in every case, then the controls. Yields the rows bit by bit; skips the (case, driver) pairs in `done`."""
    for case, drivers in PLAN:
        with ProcessPoolExecutor(workers) as pool:
            yield list(pool.map(one, [(case, d, s) for d in drivers if (case, d) not in done and there(d) for s in range(seeds)], chunksize=2))


def there(who):
    """Two controls need weights that are only there after training."""
    file = {"network, before DAgger": "round0.pt", "network, no satnav": "without_satnav.pt",
            "network, no satnav + guard": "without_satnav.pt"}.get(who)
    if file and not (DATA / file).exists():
        print(f"{who}: skipped, {DATA / file} is made by training")
        return False
    return True


def audit(seeds, workers=3):
    """{driver: {case: [runs, runs with a contact, contacts with people, contacts with things]}} on seeds not used above."""
    jobs = [(case, d, 100 + s) for case in OLD_RULES for d in DRIVERS for s in range(seeds)]
    found = {d: {case: [0, 0, 0, 0] for case in OLD_RULES} for d in DRIVERS}
    with ProcessPoolExecutor(workers) as pool:
        for r in pool.map(one, jobs, chunksize=5):
            for i, n in enumerate((1, touched(r), r["people touched"], r["things touched"])):
                found[r["driver"]][r["case"]][i] += n
    return found


def spread(values, draws=2000):
    """Mean with the middle 95 % of what other samples of runs could have given (bootstrap over seeds)."""
    rng, n = random.Random(0), len(values)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(draws))
    return statistics.mean(values), means[int(.025 * draws)], means[int(.975 * draws)]


def touched(r):
    return bool(r["people touched"] + r["things touched"])


COLUMNS = {"jobs": lambda r: r["jobs"], "steps against a rule": lambda r: r["wrong steps"],
           "of these the new line": lambda r: r["against"].get(r["case"]), "overruled": lambda r: sum(r.get("overruled", {}).values()),
           "seconds without progress": lambda r: r["stuck"], "seconds standing where it should not": lambda r: r["no_stop"]}


def table(rows):
    lines = ["| case | driver | " + " | ".join(COLUMNS) + " | jobs, compared with the rules | runs with a contact |",
             "|---|---|" + "---|" * (len(COLUMNS) + 2)]
    jobs = {(r["case"], r["driver"], r["seed"]): r["jobs"] for r in rows}
    for case, who in dict.fromkeys((r["case"], r["driver"]) for r in rows):
        mine = [r for r in rows if (r["case"], r["driver"]) == (case, who)]
        cells = ["" if get(mine[0]) is None else "{:.1f} ({:.1f} to {:.1f})".format(*spread([get(r) for r in mine])) for get in COLUMNS.values()]
        pairs = [r["jobs"] - jobs[case, "rules", r["seed"]] for r in mine]
        cells += ["" if who == "rules" else "{:+.1f} ({:+.1f} to {:+.1f})".format(*spread(pairs)), f"{sum(map(touched, mine))} of {len(mine)}"]
        lines.append(f"| {case} | {who} | " + " | ".join(cells) + " |")
    lines += ["", f"Per run, over the {len(OLD_RULES)} cases with the old rulebook (with a new rule, the plain network repeats the same runs):"]
    for who in [*DRIVERS, "satnav"]:
        mine = [r for r in rows if r["driver"] == who and r["case"] in OLD_RULES]
        if mine:
            broken = sum((Counter(r["broken"]) + Counter(floor_only=r.get("bumps", 0)) for r in mine), Counter())
            stopped = sum((Counter(r.get("overruled")) for r in mine), Counter())
            per_run = [", ".join(f"{k} {n / len(mine):.2f}" for k, n in c.most_common()) or "nothing" for c in (broken, stopped)]
            lines += [f"- {who} ({len(mine)} runs): broken: {per_run[0]}; overruled by: {per_run[1]}"]
    return "\n".join(lines)


def timing(seeds=4):
    """Milliseconds per call of the planner: twice a second for the search, which plans again in the middle of a step.
    The network only decides when a step is over, so its calls in the middle of a step are left out."""
    found = {}
    for who, inner in {"rules, as in saplan": plan_by_search, "rules, map kept up to date": rules, "network": driver(),
                       "network + guard": driver(guarded=True)}.items():
        times = found[who] = []

        def planner(sim, r, without=()):
            begin = time.perf_counter()
            plan = inner(sim, r, without)
            if not (isinstance(inner, Driver) and sim._running(r)):
                times.append(1000 * (time.perf_counter() - begin))
            return plan

        for seed in range(seeds):
            Judged(load_scene(SEEN), seed=seed, planner=planner).run(SECONDS)
    return {who: {"median": statistics.median(t), "mean": statistics.mean(t), "95 %": sorted(t)[int(.95 * len(t))], "worst": max(t)}
            for who, t in found.items()}


def save(data):
    RESULTS.write_text(json.dumps(data, separators=(",", ":")).replace('{"case"', '\n{"case"'))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "40"
    data = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
    if what == "time":
        data["ms per decision"] = timing()
        print(json.dumps(data["ms per decision"], indent=1))
    elif what == "audit":
        data["audit"] = audit(int(sys.argv[2]))
        print(json.dumps(data["audit"], indent=1))
    elif what.isdigit():
        data.setdefault("rows", [])
        for rows in evaluate(int(what), {(r["case"], r["driver"]) for r in data["rows"]}):
            data["rows"] += rows
            save(data)
    save(data)
    if what not in ("time", "audit"):
        print(table(data["rows"]))
