"""Three measurements, written to docs/*.json.

    python experiments.py horizon    the situation decides how far to look, against fixed lengths
    python experiments.py rules      what goes wrong when a group of rules is taken out
    python experiments.py audit      does the complete rulebook ever touch anybody? Many runs, because it is rare
"""
from __future__ import annotations

import json
import math
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from saplan.rules import Rulebook
from saplan.search import TICK
from saplan.sim import Simulation, pose
from saplan.world import load_scene

SETTINGS = {
    "fixed, 3 s": {"min": 3.0, "max": 3.0},
    "fixed, 8 s": {"min": 8.0, "max": 8.0},
    "fixed, 20 s": {"min": 20.0, "max": 20.0},
    "by situation": {"min": 3.0, "max": 30.0},
}
SCENES = ("scenes/shared_warehouse.yaml", "scenes/fleet_storage.yaml", "scenes/fleet_warehouse.yaml")
STUCK = 60          # [s] without moving while having a job
WORKERS = max(1, (os.cpu_count() or 2) // 3)


def blocking(sim):
    """Seconds robots stood where nobody should stop: junctions, crossings, one-lane aisles, facing traffic.
    Judged by the complete rulebook, whichever one was driving."""
    judge = Rulebook()
    return sum(TICK for f in sim.log for r in f["robots"].values()
               if r["waited"] and not judge.may_stop(sim.world, r["cell"], r["heading"]))


def one(args):
    scene, label, seed, seconds = args
    sim = Simulation(load_scene(scene), Rulebook(overrides={"horizon": SETTINGS[label]}), seed, explain=False)
    begin = time.perf_counter()
    log = sim.run(seconds)
    looks = [(r["end"] - f["t"]) * TICK for f in log for r in f["robots"].values() if r["goal"] and r["cell"] != r["goal"]]
    last = log[-1]["robots"].values()
    return {"scene": scene, "setting": label, "seed": seed, "jobs": sum(r["done"] for r in last),
            "stuck": sum(r["waited"] * TICK >= STUCK for r in last), "robots": len(last),
            "blocking": blocking(sim), "look_mean": statistics.mean(looks), "look_max": max(looks),
            "ms_per_plan": 1000 * (time.perf_counter() - begin) / (len(log) * len(last))}


PEOPLE = ("people_first", "give_way_crossing", "slow_near_people")
WITHOUT = {
    "all rules": (),
    "no rules about people": PEOPLE,
    "no prediction, only slow down": PEOPLE[:2],
    "no rules about where to stop": ("keep_junction_clear", "keep_crossing_clear", "keep_aisle_clear", "not_against_traffic"),
}


def contacts(sim, room=0.0):
    """Separate occasions on which the moving robot came closer than `room` to a person, forklift or thing.
    Uses where everybody really was, not what the robot believed."""
    size, found, last = {"walker": 0.25, "forklift": 0.45}, 0, {}
    for f, g in zip(sim.log, sim.log[1:]):
        r = f["robots"]["R1"]
        for k in range(6):
            (x, y, _), (x2, y2, _) = pose(r, f["t"] + k / 6), pose(r, f["t"] + (k + 1) / 6)
            if math.dist((x, y), (x2, y2)) < 1e-6:
                continue
            for name, m in f["movers"].items():
                at = [a + (b - a) * k / 6 for a, b in zip(m["pos"], g["movers"][name]["pos"])]
                if math.dist((x, y), at) < 0.33 + size[m["kind"]] + room:
                    found += f["t"] - last.get(name, -99) > 6
                    last[name] = f["t"]
    return found


def without(args):
    label, seed, seconds = args
    data = Rulebook().data
    data["rules"] = [r for r in data["rules"] if r["id"] not in WITHOUT[label]]
    sim = Simulation(SCENES[0], Rulebook(data), seed, explain=False)
    sim.run(seconds)
    return {"setting": label, "seed": seed, "jobs": sim.robots[0].done, "contacts": contacts(sim), "near": contacts(sim, 0.15),
            "blocking": blocking(sim), "longest_wait": max(f["robots"]["R1"]["waited"] for f in sim.log) * TICK}


def rules(seconds=300, seeds=32):
    with ProcessPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(without, [(label, seed, seconds) for label in WITHOUT for seed in range(seeds)]))
    json.dump({"seconds": seconds, "rows": rows}, open("docs/rules.json", "w"), indent=1)
    for label in WITHOUT:
        r = [x for x in rows if x["setting"] == label]
        print(f"{label:30s}", *(f"{k} {statistics.mean(x[k] for x in r):5.1f} [{min(x[k] for x in r)}-{max(x[k] for x in r)}]  "
                                for k in ("jobs", "contacts", "near", "blocking", "longest_wait")))


def audit(seconds=300, seeds=160):
    with ProcessPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(without, [("all rules", seed, seconds) for seed in range(seeds)]))
    out = {"seconds": seconds, "runs": len(rows), "runs with a contact": [r["seed"] for r in rows if r["contacts"]],
           "runs closer than 15 cm": sum(r["near"] > 0 for r in rows), "jobs": statistics.mean(r["jobs"] for r in rows),
           "fewest jobs": min(r["jobs"] for r in rows), "longest wait": max(r["longest_wait"] for r in rows)}
    json.dump(out, open("docs/audit.json", "w"), indent=1)
    print(out)


def horizon(seconds=300, seeds=6):
    jobs = [(sc, label, seed, seconds) for sc in SCENES for label in SETTINGS for seed in range(seeds)]
    with ProcessPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(one, jobs))
    json.dump({"seconds": seconds, "rows": rows}, open("docs/horizon.json", "w"), indent=1)
    for sc in SCENES:
        print(sc)
        for label in SETTINGS:
            r = [x for x in rows if x["scene"] == sc and x["setting"] == label]
            print(f"  {label:13s} jobs {statistics.mean(x['jobs'] for x in r):6.1f}  [{min(x['jobs'] for x in r)}-{max(x['jobs'] for x in r)}]"
                  f"  runs with a stuck robot {sum(x['stuck'] > 0 for x in r)}/{len(r)}  stuck robots {statistics.mean(x['stuck'] for x in r):.1f}/{r[0]['robots']}"
                  f"  blocks the way {statistics.mean(x['blocking'] for x in r):.0f} s  looks ahead mean {statistics.mean(x['look_mean'] for x in r):.1f} s, max {max(x['look_max'] for x in r):.1f} s")


if __name__ == "__main__":
    {"horizon": horizon, "rules": rules, "audit": audit}[sys.argv[1]]()
