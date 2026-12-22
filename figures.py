"""Draws everything in docs/. Usage: python figures.py [rulebook|look|charts|control|hero|fleet] (default: the still pictures)"""
from __future__ import annotations

import json
import statistics
import sys

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle

from saplan import mpc, viz
from saplan.rules import Rulebook
from saplan.sim import TICK, Simulation, pose
from saplan.viz import EGO, INK, PAPER, SOFT, tidy
from saplan.world import load_scene

GREY = "#b9b7ae"


def window(fig, box, sim, at, size):
    """A piece of floor, `size` metres, centred on `at`, in a box given in inches (left, bottom, width)."""
    fw, fh = fig.get_size_inches()
    left, bottom, width = box
    ax = fig.add_axes([left / fw, bottom / fh, width / fw, width * size[1] / size[0] / fh])
    ax.unit = width / size[0] * 72
    viz.draw_world(ax, sim.world, (at[0] - size[0] / 2, at[1] - size[1] / 2, at[0] + size[0] / 2, at[1] + size[1] / 2))
    return ax


def rulebook():
    """The same place three times; only one line differs."""
    scene = load_scene("scenes/detour.yaml")
    cases = [("The rulebook as it is", "travel_direction: cost 4", {}, "right", "Borrows the other lane, briefly."),
             ("One line changed", "travel_direction: forbid", {"travel_direction.forbid": True}, "right", "Goes round through the next aisle."),
             ("Same rules, other country", "traffic: left", {}, "left", "Drives on the left, and borrows the right.")]
    fig = plt.figure(figsize=(11, 2.95), dpi=160, facecolor=PAPER)
    for n, (title, line, rules, traffic, says) in enumerate(cases):
        box = 2 if traffic == "right" else 3                                    # always in the lane it wants to use
        sim = Simulation(dict(scene, traffic=traffic, boxes=[{"at": [8, box]}]), Rulebook(overrides=rules), explain=False)
        sim.run()
        poses, _ = mpc.track(sim.scene, sim.book["speed"], sim.log, "R1")
        left = .1 + n * 3.65
        ax = window(fig, (left, .42, 3.5), sim, (8.5, 4.5), (18, 9))
        xy = np.array(poses)[:, :2]
        ax.plot(*xy.T, c=EGO, lw=3.2, solid_capstyle="round", zorder=5)
        ax.add_patch(Rectangle((7.68, box - .32), .64, .64, fc="#3b3a36", ec=PAPER, lw=1, zorder=6))
        for sign in (1, -1):
            ax.plot([7.8, 8.2], [box - .2 * sign, box + .2 * sign], c=PAPER, lw=.9, zorder=7)
        for cell, label in (("S", "start"), ("G", "goal")):
            x, y = sim.world.stations[cell]
            ax.text(x + .65, y, label, fontsize=7.5, color=INK, va="center", zorder=9)
        ax.plot(*sim.world.stations["S"], "o", ms=8, mfc=EGO, mec=PAPER, zorder=8)
        ax.plot(*sim.world.stations["G"], "s", ms=8, mfc=PAPER, mec=EGO, mew=2, zorder=8)
        fig.text(left / 11, .97, title, fontsize=11, weight="bold", color=INK, va="top")
        fig.text(left / 11, .875, line, fontsize=9, family="Menlo", color=EGO, va="top")
        fig.text(left / 11, .03, says, fontsize=9.5, color=INK, va="bottom")
    fig.savefig("docs/rulebook.png")


def look():
    """Three moments of one drive: how far it looks is decided by where it is."""
    sim = Simulation("scenes/shared_warehouse.yaml", seed=2)
    sim.run(130)
    rows = [(f["t"], (f["robots"]["R1"]["end"] - f["t"]) * TICK, set(f["why"]), f["robots"]["R1"]) for f in sim.log]
    moving = [r for r in rows if r[3]["goal"] and any(s.a != s.b for s in r[3]["steps"][:1])]

    def tags(r):
        return {tag for s in r[3]["steps"] for c in s.cells for tag in sim.world.places[c].tags}
    calm = next(r for r in moving if r[1] == 3.0 and not tags(r) & {"junction", "crossing", "single_lane"})
    junction = max((r for r in moving if "junction" in tags(r) and "single_lane" not in tags(r)), key=lambda r: r[1])
    aisle = max((r for r in moving if "single_lane" in tags(r)), key=lambda r: r[1])
    fig = plt.figure(figsize=(11, 3.75), dpi=160, facecolor=PAPER)
    for n, (r, text) in enumerate(((calm, "Open lane: it can stop anywhere."), (junction, "Junction and crossing ahead:\nit looks until it is through."),
                                   (aisle, "One-lane aisle, no passing place:\nit looks to the far end first."))):
        t, seconds, _, robot = r
        cells = np.array([robot["cell"]] + [s.b for s in robot["steps"]])
        size = (14, 10.5)
        at = np.clip(cells.mean(0), np.array(size) / 2 - .5, np.array(sim.world.size) - np.array(size) / 2 - .5)
        left = .1 + n * 3.65
        ax = window(fig, (left, .4, 3.5), sim, at, size)
        viz.draw_frame(ax, sim, sim.log[t], t)
        fig.text(left / 11, .965, f"{seconds:.0f} s", fontsize=19, weight="bold", color=EGO, va="top")
        fig.text((left + (.95 if seconds >= 10 else .72)) / 11, .95, text, fontsize=9.2, color=INK, va="top", linespacing=1.25)
    fig.text(.1 / 11, .03, "Thick line: reserved, the robot will drive this.   Dots: forecast.   Blue floor: what it can see.", fontsize=8.5, color=SOFT)
    fig.savefig("docs/look_ahead.png")


def _bars(ax, names, rows, key, best, fmt="{:.0f}", spread=True, top=None):
    top = top or max(max(x[key] for x in rows[n]) for n in names) or 1
    for y, n in enumerate(names):
        v = [x[key] for x in rows[n]]
        mean = statistics.mean(v)
        ax.barh(y, mean, height=.58, color=EGO if n == best else GREY, lw=0)
        if spread and max(v) > min(v):
            ax.plot([min(v), max(v)], [y, y], c=INK, lw=1, zorder=3)
        ax.text((max(v) if spread else mean) + top * .03, y, fmt.format(mean), va="center", fontsize=8.5, color=INK, weight="bold" if n == best else "normal")
    ax.set(ylim=(len(names) - .45, -.55), xlim=(0, top * 1.16), yticks=range(len(names)), yticklabels=[])
    tidy(ax, "x")
    ax.spines["bottom"].set_visible(False)


def charts():
    data = json.load(open("docs/horizon.json"))
    names = ["fixed, 3 s", "fixed, 8 s", "fixed, 20 s", "by situation"]
    fig, axes = plt.subplots(3, 3, figsize=(10, 5.6), dpi=160, facecolor=PAPER, gridspec_kw={"left": .215, "right": .985, "top": .885, "bottom": .06, "wspace": .12, "hspace": .5})
    for row, (scene, title) in enumerate((("shared_warehouse", "1 robot\namong people"), ("fleet_storage", "5 robots\none-lane aisles"), ("fleet_warehouse", "10 robots\nwarehouse"))):
        rows = {n: [dict(x, stuck_share=100 * x["stuck"] / x["robots"]) for x in data["rows"] if scene in x["scene"] and x["setting"] == n] for n in names}
        for col, (key, head, fmt) in enumerate((("jobs", "Jobs done in 5 minutes", "{:.0f}"), ("stuck_share", "Robots stuck at the end [%]", "{:.0f}"), ("look_mean", "Average look-ahead [s]", "{:.0f}"))):
            ax = axes[row, col]
            _bars(ax, names, rows, key, "by situation", fmt, top=100 if key == "stuck_share" else None)
            if row == 0:
                ax.set_title(head, fontsize=9.5, weight="bold", loc="left", color=INK, pad=8)
            if col == 0:
                ax.set_yticklabels(names, fontsize=8.5, color=INK)
                ax.text(-.7, .5, title, transform=ax.transAxes, fontsize=9.5, weight="bold", va="center", color=INK)
    fig.text(.012, .955, "Does looking further ahead help?", fontsize=12.5, weight="bold", color=INK)
    fig.text(.985, .958, f"bars: mean of 6 runs, line: lowest to highest", fontsize=8, color=SOFT, ha="right")
    fig.savefig("docs/horizon.png")

    data = json.load(open("docs/rules.json"))
    names = ["all rules", "no rules about people", "no prediction, only slow down", "no rules about where to stop"]
    rows = {n: [x for x in data["rows"] if x["setting"] == n] for n in names}
    fig, axes = plt.subplots(1, 3, figsize=(10, 2.5), dpi=160, facecolor=PAPER, gridspec_kw={"left": .235, "right": .985, "top": .72, "bottom": .12, "wspace": .12})
    for ax, (key, head, fmt) in zip(axes, (("contacts", "Contacts while moving", "{:.1f}"), ("jobs", "Jobs done", "{:.1f}"), ("blocking", "Seconds blocking the way", "{:.0f}"))):
        _bars(ax, names, rows, key, "all rules", fmt)
        ax.set_title(head, fontsize=9.5, weight="bold", loc="left", color=INK, pad=8)
    axes[0].set_yticklabels(names, fontsize=8.5, color=INK)
    fig.text(.012, .92, "What do the rules buy?", fontsize=12.5, weight="bold", color=INK)
    fig.text(.985, .925, f"one robot among people, {len(rows[names[0]])} runs of 5 minutes; bars: mean, line: lowest to highest", fontsize=8, color=SOFT, ha="right")
    fig.savefig("docs/rules.png")


def control():
    """What the controller is given, and what it makes of it: passing a box."""
    sim = Simulation("scenes/detour.yaml", explain=False)
    sim.run()
    poses, _ = mpc.track(sim.scene, sim.book["speed"], sim.log, "R1")
    xy, begin, end = np.array(poses)[:, :2], 0, 0
    t = np.arange(len(xy)) / 6 * TICK
    speed = np.r_[np.hypot(*np.diff(xy, axis=0).T) / (TICK / 6), 0]
    limit, low, high = [], [], []
    for i in range(len(xy)):
        f = sim.log[i // 6]
        s = next((s for s in f["robots"]["R1"]["steps"] if s.t0 <= i / 6 < s.t1), None)
        cells = s.cells if s else (f["robots"]["R1"]["cell"],)
        limit.append(s.limit if s and s.limit else sim.book["speed"])
        low.append(min(c[1] for c in cells) - .5 + mpc.RADIUS)
        high.append(max(c[1] for c in cells) + .5 - mpc.RADIUS)
    begin, end = np.argmax(xy[:, 0] > 4), np.argmax(xy[:, 0] > 13)
    fig = plt.figure(figsize=(11, 3.3), dpi=160, facecolor=PAPER)
    ax = window(fig, (.1, .5, 5.2), sim, (8.5, 2.5), (12, 4.6))
    f = sim.log[begin // 6 + 3]
    for s in f["robots"]["R1"]["steps"]:
        for c in s.cells:
            ax.add_patch(Rectangle((c[0] - .5, c[1] - .5), 1, 1, fc=EGO, ec="none", alpha=.10, zorder=3))
    grid = np.array([pose(sim.log[i // 6]["robots"]["R1"], i / 6)[:2] for i in range(begin, end)])
    ax.plot(*grid.T, c=INK, lw=1.2, ls=(0, (3, 2)), zorder=5)
    ax.plot(*xy[begin:end].T, c=EGO, lw=3, zorder=6)
    ax.add_patch(Rectangle((7.68, 1.68), .64, .64, fc="#3b3a36", ec=PAPER, lw=1, zorder=6))
    fig.text(.1 / 11, .955, "From cells to motion", fontsize=12.5, weight="bold", color=INK, va="top")
    fig.text(.1 / 11, .05, "Dashed: the plan on the grid.   Blue: what the controller drives.   Shaded: floor it owns.", fontsize=8.5, color=SOFT)
    a = fig.add_axes([.535, .56, .45, .3])
    a.fill_between(t, low, high, step="post", color=EGO, alpha=.18, lw=0)
    a.plot(t, xy[:, 1], c=EGO, lw=2)
    a.set_title("Position across the aisle [m], inside its corridor", loc="left", fontsize=9, weight="bold", color=INK)
    b = fig.add_axes([.535, .12, .45, .28])
    b.step(t, limit, where="post", c=INK, lw=1.2, ls=(0, (3, 2)))
    b.plot(t, speed, c=EGO, lw=2)
    b.set_title("Speed [m/s], below its limit (dashed)", loc="left", fontsize=9, weight="bold", color=INK)
    for ax in (a, b):
        tidy(ax)
        ax.set_xlim(t[begin], t[end])
    b.set_ylim(0, 1.35)
    a.set_ylim(1.6, 3.4)
    b.set_xlabel("time [s]", fontsize=7.5, color=SOFT, labelpad=1)
    fig.savefig("docs/control.png")


def hero(seed=19, start=52, stop=82):
    sim = Simulation("scenes/shared_warehouse.yaml", seed=seed)
    sim.run(stop)
    poses, _ = mpc.drive(sim)
    viz.save(viz.film(sim, poses, every=3, start=start, stop=stop, follow=True), "docs/hero.gif", TICK / 2 / 2.5)


def fleet(stop=45):
    sim = Simulation("scenes/fleet_warehouse.yaml", watch="R9")
    sim.run(stop)
    poses, _ = mpc.drive(sim)
    viz.save(viz.film(sim, poses, every=3, start=5, stop=stop, width=8.4), "docs/fleet.gif", TICK / 2 / 3)


if __name__ == "__main__":
    chosen = sys.argv[1:] or ["rulebook", "look", "charts", "control"]
    for name in chosen:
        {"rulebook": rulebook, "look": look, "charts": charts, "control": control, "hero": hero, "fleet": fleet}[name]()
