"""Drives around in training buildings and writes down, at every decision, what the robot saw and what the rules would do.

    python -m learn.collect 0 400            round 0: the rules drive (with now and then a random move, to see mistakes)
    python -m learn.collect 1 150            round 1, 2, ...: the network drives, the rules only say what they would do
"""
from __future__ import annotations

import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from saplan.sim import Simulation
from saplan.world import load_scene

from .drivers import MOVES, PACES, Driver, expert
from .layouts import random_scene
from .observe import SCALE, Eyes

DATA = Path("out/learn")
SEEN = "scenes/shared_warehouse.yaml"       # the one known building used in training; one run in four
FIRST_SEED = 100_000                        # evaluation uses seeds below 1000
WORKERS, SECONDS, STUMBLE = 3, 240, 0.08


class Recorder:
    """Proposes what `drive` proposes, and keeps (picture, goal, move of the rules, pace of the rules)."""

    def __init__(self, world, drive=None, seed=0):
        self.eyes, self.drive, self.rng, self.rows = Eyes(world), drive, random.Random(seed), []

    def __call__(self, sim, r):
        pic, goal = self.eyes(sim, r)
        advice = expert(sim, r)
        move, pace = advice[0]
        pic = (pic * SCALE).round().astype(np.int8)
        if not self.rows or (pic != self.rows[-1][0]).any() or move != self.rows[-1][2]:     # waiting is learned once
            self.rows.append((pic, goal, move, PACES.index(pace)))
        if self.drive:
            return self.drive(sim, r)
        if self.rng.random() < STUMBLE:
            return [(self.rng.randrange(len(MOVES)), self.rng.choice(PACES))]
        return advice


def one(args):
    round_, i = args
    seed = FIRST_SEED * (round_ + 1) + i
    scene = load_scene(SEEN) if i % 4 == 0 else random_scene(seed)
    drive = None
    if round_:
        from .model import Network
        drive = Network.load(DATA / f"round{round_ - 1}.pt").propose
    sim = Simulation(scene, seed=seed, explain=False)
    recorder = Recorder(sim.world, drive, seed)
    sim.planner = Driver(recorder, guarded=bool(round_) and i % 2 == 1)      # half of the runs with the guard
    sim.run(SECONDS)
    return [np.array(column) for column in zip(*recorder.rows)]


def collect(round_, runs, workers=WORKERS):
    with ProcessPoolExecutor(workers) as pool:
        parts = [p for p in pool.map(one, [(round_, i) for i in range(runs)], chunksize=4) if p]
    pic, goal, move, pace = (np.concatenate(c) for c in zip(*parts))
    DATA.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(DATA / f"round{round_}.npz", pic=pic, goal=goal, move=move, pace=pace,
                        run=np.repeat(np.arange(len(parts)), [len(p[2]) for p in parts]))
    share = np.bincount(move, minlength=len(MOVES)) / len(move)
    print(f"round {round_}: {len(move)} decisions from {runs} runs; " + ", ".join(f"{m} {s:.0%}" for m, s in zip(MOVES, share)))


if __name__ == "__main__":
    collect(int(sys.argv[1]), int(sys.argv[2]))
