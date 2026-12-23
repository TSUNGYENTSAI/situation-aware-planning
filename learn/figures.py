"""Draws new_rule.png (from results.json), detour.png and side_by_side.gif.   python -m learn.figures [chart|detour|gif]"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle

from saplan import viz
from saplan.facts import against_lane
from saplan.rules import Rulebook
from saplan.sim import TICK, pose
from saplan.viz import EGO, INK, PAPER, PERSON, SOFT, tidy
from saplan.world import load_scene

from .evaluate import DRIVERS, RESULTS, simulate, spread
from .judge import Judged

HERE, GREY = Path(__file__).parent, "#b9b7ae"
PANELS = (("new rule: forbid", "travel_direction\n  cost: 4  >  forbid: true", "Never drive against the lane", "The guard follows at once."),
          ("new rule: limit", "slow_near_people\n  limit: 0.6  >  limit: 0.4", "Slower near people", "The guard follows at once."),
          ("new rule: price", "travel_direction\n  level: efficiency  >  courtesy", "Rather go round than borrow a lane",
           "The guard does not: a price is not a no."))


def chart():
    """Three one-line changes, made after training. Before and after, for each driver."""
    rows = json.loads(RESULTS.read_text())["rows"]
    seeds = len({r["seed"] for r in rows})

    def bars(ax, case, value, fmt):
        top = 0
        for y, who in enumerate(DRIVERS):
            for k, (where, color) in enumerate((("known building", GREY), (case, EGO))):
                mean, low, high = spread([value(r, case) for r in rows if r["driver"] == who and r["case"] == where])
                at = y + (-.19, .19)[k]
                ax.barh(at, mean, height=.33, color=color, lw=0)
                ax.plot([low, high], [at, at], c=INK, lw=1, zorder=3)
                ax.text(high, at, "  " + fmt.format(mean), va="center", fontsize=8.5, color=INK, weight="bold" if k else "normal")
                top = max(top, high)
        ax.set(ylim=(len(DRIVERS) - .45, -.55), yticks=range(len(DRIVERS)), yticklabels=[])
        tidy(ax, "x")
        ax.spines["bottom"].set_visible(False)
        return top

    fig, axes = plt.subplots(2, 3, figsize=(10, 5.3), dpi=160, facecolor=PAPER, gridspec_kw={
        "left": .145, "right": .985, "top": .69, "bottom": .055, "wspace": .12, "hspace": .42})
    for (value, title, fmt), line in zip(((lambda r, case: r["against"].get(case, 0), "Steps against the new line, per run", "{:.1f}"),
                                          (lambda r, case: r["jobs"], "Jobs done, per run", "{:.1f}")), axes):
        tops = [bars(ax, case, value, fmt) for ax, (case, *_) in zip(line, PANELS)]
        for ax, top in zip(line, tops):
            ax.set_xlim(0, top * 1.22)
            ax.locator_params(axis="x", nbins=5, integer=True)
            ax.set_title(title, fontsize=8.8, loc="left", color=INK, weight="bold", pad=5)
        line[0].set_yticklabels(DRIVERS, fontsize=9, color=INK)
    for ax, (_, code, says, verdict) in zip(axes[0], PANELS):
        ax.text(0, 1.66, says, transform=ax.transAxes, fontsize=10.5, weight="bold", color=INK)
        ax.text(0, 1.53, verdict, transform=ax.transAxes, fontsize=9.5, color=INK)
        ax.text(0, 1.22, code.replace(">", "\N{RIGHTWARDS ARROW}"), transform=ax.transAxes, fontsize=8, family=["Menlo", "DejaVu Sans Mono"],
                color=SOFT, linespacing=1.3)
    fig.text(.012, .945, "One line of the rulebook is changed after training. Who follows?", fontsize=13, weight="bold", color=INK)
    fig.text(.985, .95, f"mean of {seeds} unseen runs of 4 minutes, with its 95 % range", fontsize=8, color=SOFT, ha="right")
    for x, color, text in ((.655, GREY, "driving by the old line"), (.825, EGO, "driving by the new line")):
        fig.patches.append(Rectangle((x, .903), .012, .02, transform=fig.transFigure, fc=color))
        fig.text(x + .017, .913, text, fontsize=8.5, color=INK, va="center")
    fig.savefig(HERE / "new_rule.png")


def detour(seconds=60):
    """The place of docs/rulebook.png, with the new rule and a box that nobody takes away."""
    scene, wide = load_scene("scenes/detour.yaml"), 3.5
    fig = plt.figure(figsize=(11, 3.3), dpi=160, facecolor=PAPER)
    fig.text(.1 / 11, .97, "One line changed after training:", fontsize=11, color=INK, va="top")
    fig.text(2.32 / 11, .968, "travel_direction: forbid", fontsize=10, family=["Menlo", "DejaVu Sans Mono"], color=EGO, va="top")
    for n, (who, make) in enumerate(DRIVERS.items()):
        sim = Judged(scene, Rulebook(overrides={"travel_direction.forbid": True}), planner=make())
        sim.run(seconds)
        end = next((f["t"] for f in sim.log if f["robots"]["R1"]["done"]), len(sim.log))
        left = .1 + n * 3.65
        ax = fig.add_axes([left / 11, .42 / 3.3, wide / 11, wide / 2 / 3.3])
        ax.unit = wide / 18 * 72
        viz.draw_world(ax, sim.world, (-.5, 0, 17.5, 9))
        for s in _against(sim).values():
            ax.add_patch(Rectangle((s.b[0] - .5, s.b[1] - .5), 1, 1, fc=PERSON, alpha=.38, ec="none", zorder=2.8))
        ax.plot(*_smooth(sim, 0, end)[:, :2].T, c=EGO, lw=3.2, solid_capstyle="round", zorder=5)
        ax.add_patch(Rectangle((7.68, 1.68), .64, .64, fc="#3b3a36", ec=PAPER, lw=1, zorder=6))
        for sign in (1, -1):
            ax.plot([7.8, 8.2], [2 - .2 * sign, 2 + .2 * sign], c=PAPER, lw=.9, zorder=7)
        for cell, label, style in (("S", "start", {"marker": "o", "mfc": EGO, "mec": PAPER}), ("G", "goal", {"marker": "s", "mfc": PAPER, "mec": EGO, "mew": 2})):
            x, y = sim.world.stations[cell]
            ax.text(x + .65, y, label, fontsize=7.5, color=INK, va="center", zorder=9)
            ax.plot(x, y, ms=8, zorder=8, **style)
        done, wrong = end < len(sim.log), len(_against(sim))
        fig.text(left / 11, .845, TITLES[who], fontsize=11, weight="bold", color=INK, va="top")
        fig.text(left / 11, .03, (f"There in {end * TICK:.0f} s" if done else f"Not there after {seconds} s")
                 + (f", with {wrong} steps against the rule." if wrong else ", no step against the rule."), fontsize=9.5, color=INK, va="bottom")
        fig.text(left / 11, .765, ("reads the new line and searches again", "has never seen the new line",
                                   "every step is checked against the new line")[n], fontsize=9, color=SOFT, va="top")
    fig.savefig(HERE / "detour.png")


TITLES = {"rules": "Rules (search)", "network": "Network alone", "network + guard": "Network, rulebook as guard"}
SUB, SPAN, WIDE = 4, (23.6, 18.8), 5.0        # pictures per tick, metres shown, inches per panel


def _smooth(sim, first, last):
    """The driven grid motion, a little rounded for the eye. x, y, angle at SUB moments per tick."""
    raw = np.array([pose(sim.log[min(max(i // SUB, 0), len(sim.log) - 1)]["robots"]["R1"], i / SUB)
                    for i in range(first * SUB - 8, last * SUB + 8)])
    raw[:, 2] = np.unwrap(raw[:, 2])
    kernel = np.hanning(7) / np.hanning(7).sum()
    return np.stack([np.convolve(c, kernel, "same") for c in raw.T], 1)[8:-8]


def _against(sim):
    """Ticks at which a step starts that the new line speaks against."""
    return {s.t0: s for f in sim.log for s in f["robots"]["R1"]["steps"][:1] if s.t0 == f["t"] and against_lane(sim.world, sim.robots[0], s)}


def _panel(fig, left, sim, paths, i, k, first, centre, title, wrong, vetoes):
    w, h = fig.get_size_inches()
    box = WIDE * SPAN[1] / SPAN[0]
    ax = fig.add_axes([left / w, .62 / h, WIDE / w, box / h])
    ax.unit = WIDE / SPAN[0] * 72
    x0, y0 = centre[0] - SPAN[0] / 2, centre[1] - SPAN[1] / 2
    viz.draw_world(ax, sim.world, (x0, y0, x0 + SPAN[0], y0 + SPAN[1]))
    at = (i - first) * SUB + k
    for s in (s for t, s in wrong.items() if first <= t <= i):
        ax.add_patch(Rectangle((s.b[0] - .5, s.b[1] - .5), 1, 1, fc=PERSON, alpha=.38, ec="none", zorder=2.8))
    ax.plot(*paths[:at + 1, :2].T, c=EGO, lw=3, alpha=.4, solid_capstyle="round", zorder=3)
    viz.draw_frame(ax, sim, sim.log[i], i + k / SUB, {"R1": paths[at]})
    x, y = paths[at, :2]
    says = next((text for t, text in vetoes if 0 <= i - t < 7), None)
    if says:
        side = 1 if x + 10 < x0 + SPAN[0] else -1                              # beside the robot, where the racks are
        ax.annotate(says, (x + .5 * side, y), (x + 5.6 * side, y), ha="center", va="center", fontsize=9, weight="bold", color=PAPER, zorder=20,
                    bbox={"boxstyle": "round,pad=.4", "fc": INK, "ec": "none"}, arrowprops={"arrowstyle": "-", "color": INK, "lw": 1.6})
    count = sum(first <= t <= i for t in wrong)
    fig.text(left / w, (.62 + box + .1) / h, title, fontsize=12, weight="bold", color=INK, va="bottom")
    fig.text(left / w, .33 / h, f"{count}", fontsize=17, weight="bold", color=PERSON if count else INK, va="center")
    fig.text((left + .36) / w, .33 / h, "steps against the new rule", fontsize=9.5, color=INK, va="center")
    done = sim.log[i]["robots"]["R1"]["done"] - sim.log[first]["robots"]["R1"]["done"]
    fig.text((left + WIDE) / w, .33 / h, "job done" if done else "on its way", fontsize=9.5, color=INK, weight="bold" if done else "normal",
             va="center", ha="right")


def gif(seed=508, first=104, last=218, centre=(26.0, 14.6), every=2):
    case = "new rule: forbid"
    sims = [simulate(case, who, seed, last * TICK + 3) for who in ("network", "network + guard")]
    paths = [_smooth(sim, first, last) for sim in sims]
    vetoes = [[], [(t, "not allowed: " + sims[1].book.rules[why]["why"]) for t, *_, why in sims[1].planner.log if why == "travel_direction"]]
    wrong = [_against(sim) for sim in sims]
    height, width, images = WIDE * SPAN[1] / SPAN[0] + 1.5, 2 * WIDE + .5, []
    for at in range(0, (last - first) * SUB, every):
        i, k = first + at // SUB, at % SUB
        fig = plt.figure(figsize=(width, height), dpi=86, facecolor=PAPER)
        fig.text(.15 / width, 1 - .12 / height, "New rule, added after training: never drive against the lane", fontsize=13, weight="bold", color=INK, va="top")
        fig.text(1 - .15 / width, 1 - .15 / height, f"{i * TICK + k * TICK / SUB:.0f} s", fontsize=10, color=SOFT, va="top", ha="right")
        for n, title in enumerate(list(TITLES.values())[1:]):
            _panel(fig, .15 + n * (WIDE + .2), sims[n], paths[n], i, k, first, centre, title, wrong[n], vetoes[n])
        images.append(viz.render(fig))
    viz.save(images, HERE / "side_by_side.gif", TICK / SUB * every / 3)


if __name__ == "__main__":
    for name in sys.argv[1:] or ["chart", "detour", "gif"]:
        globals()[name]()
