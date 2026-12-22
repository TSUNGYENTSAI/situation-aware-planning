"""Same scenes, same seeds, same dice for everybody, judged by the same rulebook. Writes learn/results.json.

    python -m learn.evaluate 30              30 unseen seeds per case and driver, 240 s each
    python -m learn.evaluate time            time per decision, one process, nothing else running
"""
from __future__ import annotations

import json
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from saplan.rules import Rulebook
from saplan.sim import plan_by_search
from saplan.world import load_scene

from .drivers import MOVES, PACES, Driver, build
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
         "rule change: forbid":    (SEEN, {}, {"travel_direction.forbid": True}),
         "rule change: limit":     (SEEN, {}, {"slow_near_people.limit": 0.4}),
         "rule change: price":     (SEEN, {}, {"travel_direction.level": "courtesy"})}


def by_satnav(sim, r):
    """No learning at all: always the move that gets closest to the goal over bare floor, at full speed."""
    far = floor_distance(sim.world, r.goal)
    steps = {m: build(r.cell, r.heading, 0, m, PACES[-1]) for m in range(len(MOVES))}
    return [(m, PACES[-1]) for m in sorted(steps, key=lambda m: (far.get(steps[m].b, 1e9), steps[m].t1))]


def by_dice(sim, r):
    rng = random.Random(f"{sim.now} {sim.seed}")
    return [(m, PACES[-1]) for m in rng.sample(range(len(MOVES)), len(MOVES))]


DRIVERS = {"rules": lambda: None, "network": driver, "network + guard": lambda: driver(guarded=True)}
CONTROLS = {"satnav + guard": lambda: Driver(by_satnav, True), "dice + guard": lambda: Driver(by_dice, True),
            "network, no protective stop": driver}


def simulate(case, who, seed, seconds=SECONDS, **kw):
    path, changes, rules = CASES[case]
    scene = dict(load_scene(path), **changes)
    planner = {**DRIVERS, **CONTROLS}[who]()
    sim = Judged(scene, Rulebook(overrides={**scene.get("rules", {}), **rules}), seed, planner=planner,
                 reflex="no protective stop" not in who, **kw)
    sim.run(seconds)
    return sim


def one(args):
    case, who, seed = args
    sim = simulate(case, who, seed)
    row = {"case": case, "driver": who, "seed": seed, **verdict(sim)}
    row["against the lane"] = sum(s.t0 == f["t"] and against(sim, s) for f in sim.log for s in f["robots"]["R1"]["steps"][:1])
    if isinstance(sim.planner, Driver):
        log = sim.planner.log
        row["bumps"] = sum(why == "wall" for *_, why in log)
        row["decisions"], row["overruled"] = len(log), sum((a.b, a.heading) != (b.b, b.heading) for _, a, b, _ in log)
        row["slowed"] = sum(b.limit < a.limit and a.b == b.b and a.a != a.b for _, a, b, _ in log)
        row["nothing allowed"] = sum(why == "nothing allowed" for *_, why in log)
    return row


def against(sim, step):
    from saplan.facts import against_lane
    return against_lane(sim.world, sim.robots[0], step)


def evaluate(seeds, cases=CASES, controls=True, workers=3):
    jobs = [(c, d, s) for c in cases for d in DRIVERS for s in range(seeds)]
    if controls:
        jobs += [("known building", d, s) for d in CONTROLS for s in range(seeds)]
    with ProcessPoolExecutor(workers) as pool:
        return list(pool.map(one, jobs, chunksize=3))


def spread(values, draws=2000):
    """Mean with the middle 95 % of what other samples of runs could have given (bootstrap over seeds)."""
    rng, n = random.Random(0), len(values)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(draws))
    return statistics.mean(values), means[int(.025 * draws)], means[int(.975 * draws)]


def table(rows):
    keys = {"jobs": lambda r: r["jobs"], "people": lambda r: r["people touched"], "things": lambda r: r["things touched"],
            "no way on [s]": lambda r: r["stuck"], "stands wrong [s]": lambda r: r["no_stop"],
            "broken steps": lambda r: sum(r["broken"].values()) + r.get("bumps", 0),
            "against lane": lambda r: r["against the lane"], "overruled": lambda r: r.get("overruled", 0)}
    lines = ["| case | driver | " + " | ".join(keys) + " |", "|---|---|" + "---|" * len(keys)]
    for case, who in dict.fromkeys((r["case"], r["driver"]) for r in rows):
        mine = [r for r in rows if (r["case"], r["driver"]) == (case, who)]
        cells = ["{:.1f} ({:.1f} to {:.1f})".format(*spread([f(r) for r in mine])) for f in keys.values()]
        lines.append(f"| {case} | {who} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def timing(seeds=4):
    """Milliseconds for one decision (ticks in the middle of a step are not counted)."""
    found = {}
    for who, make in DRIVERS.items():
        times = found[who] = []
        inner = make() or plan_by_search

        def planner(sim, r, without=()):
            begin = time.perf_counter()
            plan = inner(sim, r, without)
            if not sim._running(r):
                times.append(1000 * (time.perf_counter() - begin))
            return plan

        for seed in range(seeds):
            Judged(load_scene(SEEN), seed=seed, planner=planner).run(SECONDS)
    return {who: {"median": statistics.median(t), "mean": statistics.mean(t), "95 %": sorted(t)[int(.95 * len(t))], "worst": max(t)}
            for who, t in found.items()}


if __name__ == "__main__":
    data = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
    if sys.argv[1:] == ["time"]:
        data["ms per decision"] = timing()
        print(json.dumps(data["ms per decision"], indent=1))
    else:
        data["seconds"], data["rows"] = SECONDS, evaluate(int(sys.argv[1]) if len(sys.argv) > 1 else 30)
        print(table(data["rows"]))
    RESULTS.write_text(json.dumps(data, separators=(",", ":")).replace('{"case"', '\n{"case"'))
