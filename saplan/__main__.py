"""python -m saplan scenes/shared_warehouse.yaml --gif out/run.gif"""
import argparse
from pathlib import Path

from . import mpc, viz
from .sim import TICK, Simulation


def main():
    ap = argparse.ArgumentParser(prog="saplan", description="Run a scene and draw it.")
    ap.add_argument("scene")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--watch", help="whose thoughts to show, e.g. R2")
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--start", type=float, default=0.0, help="first second to draw")
    ap.add_argument("--speed", type=float, default=3.0, help="times real time")
    ap.add_argument("--every", type=int, default=2, help="1 = smoothest, 3 = smallest file")
    ap.add_argument("--follow", action="store_true", help="close-up that follows the watched robot")
    ap.add_argument("--gif", default="out/run.gif", help="file to write, .gif or .webp")
    a = ap.parse_args()
    sim = Simulation(a.scene, seed=a.seed, watch=a.watch)
    sim.run(a.seconds)
    for r in sim.robots:
        print(f"{r.name}: {r.done} jobs, rules used {dict(sorted(r.ledger.items()))}")
    poses, stats = mpc.drive(sim)
    print(f"controller: {sum(s['solves'] for s in stats.values())} problems solved, {sum(s['failed'] for s in stats.values())} failed")
    Path(a.gif).parent.mkdir(parents=True, exist_ok=True)
    images = viz.film(sim, poses, every=a.every, start=a.start, stop=a.seconds, follow=a.follow)
    print(viz.save(images, a.gif, TICK / 6 * a.every / a.speed))


if __name__ == "__main__":
    main()
