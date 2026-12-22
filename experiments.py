"""Measures what the situation-dependent horizon buys, against fixed ones. Writes docs/horizon.json."""
from __future__ import annotations

import json
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from saplan.rules import Rulebook
from saplan.search import TICK
from saplan.sim import Simulation
from saplan.world import load_scene

SETTINGS = {
    "fixed, 3 s": {"min": 3.0, "max": 3.0},
    "fixed, 8 s": {"min": 8.0, "max": 8.0},
    "fixed, 20 s": {"min": 20.0, "max": 20.0},
    "by situation": {"min": 3.0, "max": 30.0},
}
SCENES = ("scenes/fleet_storage.yaml", "scenes/fleet_warehouse.yaml")
STUCK = 60          # [s] without moving while having a job


def one(args):
    scene, label, seed, seconds = args
    sim = Simulation(load_scene(scene), Rulebook(overrides={"horizon": SETTINGS[label]}), seed)
    sim._why = lambda *_: []
    begin = time.perf_counter()
    log = sim.run(seconds)
    looks = [(r["end"] - f["t"]) * TICK for f in log for r in f["robots"].values() if r["goal"] and r["cell"] != r["goal"]]
    last = log[-1]["robots"].values()
    return {"scene": scene, "setting": label, "seed": seed, "jobs": sum(r["done"] for r in last),
            "stuck": sum(r["waited"] * TICK >= STUCK for r in last), "robots": len(last),
            "look_mean": statistics.mean(looks), "look_max": max(looks),
            "ms_per_plan": 1000 * (time.perf_counter() - begin) / (len(log) * len(last))}


if __name__ == "__main__":
    seconds, seeds = 300, range(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
    jobs = [(sc, label, seed, seconds) for sc in SCENES for label in SETTINGS for seed in seeds]
    with ProcessPoolExecutor(8) as pool:
        rows = list(pool.map(one, jobs))
    json.dump({"seconds": seconds, "rows": rows}, open("docs/horizon.json", "w"), indent=1)
    for sc in SCENES:
        print(sc)
        for label in SETTINGS:
            r = [x for x in rows if x["scene"] == sc and x["setting"] == label]
            print(f"  {label:13s} jobs {statistics.mean(x['jobs'] for x in r):6.1f}  [{min(x['jobs'] for x in r)}-{max(x['jobs'] for x in r)}]"
                  f"  runs with a stuck robot {sum(x['stuck'] > 0 for x in r)}/{len(r)}  stuck robots {statistics.mean(x['stuck'] for x in r):.1f}/{r[0]['robots']}"
                  f"  looks ahead mean {statistics.mean(x['look_mean'] for x in r):.1f} s, max {max(x['look_max'] for x in r):.1f} s")
