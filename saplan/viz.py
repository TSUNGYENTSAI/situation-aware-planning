"""2D drawings of a run: the map on the left, what the watched robot is thinking on the right."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, Polygon, Rectangle
from PIL import Image

from .mpc import RADIUS
from .sim import TICK, pose
from .world import DIRS

INK, SOFT, FAINT, PAPER = "#191919", "#666666", "#c9c9c4", "#ffffff"
FLOOR, MAIN, NARROW, JUNCTION, WALK = "#f1f0ec", "#e3e0d6", "#d3e8dd", "#d3d0c4", "#fbeec2"
RACK, BAY = "#a3a097", "#b4b1a8"
EGO, URGENT, OTHER, PERSON, TRUCK = "#257de0", "#f47230", "#55534e", "#ec4647", "#8a5a00"
plt.rcParams.update({"font.family": ["Helvetica Neue", "Arial", "DejaVu Sans"], "font.size": 9})


def draw_world(ax, world):
    w, h = world.size
    ax.add_patch(Rectangle((-.5, -.5), w, h, fc=RACK, ec="none", zorder=0))
    for x in range(w):                                                     # shelf bays
        for y in range(h):
            if (x, y) not in world.places:
                ax.add_patch(Rectangle((x - .44, y - .44), .88, .88, fc=BAY, ec="none", zorder=0))
    for (x, y), p in world.places.items():
        color = FLOOR
        for tag, c in (("main", MAIN), ("single_lane", NARROW), ("junction", JUNCTION), ("walkway", WALK)):
            if tag in p.tags:
                color = c
        ax.add_patch(Rectangle((x - .5, y - .5), 1, 1, fc=color, ec=color, lw=.8, zorder=1))
        if "station" in p.tags:
            ax.add_patch(Rectangle((x - .38, y - .38), .76, .76, fc=PAPER, ec=SOFT, lw=.8, zorder=2))
    for (x, y), p in world.places.items():
        if "crossing" in p.tags:                                           # zebra, stripes along the road
            along_x = p.dirs <= {"E", "W"}
            for k in (-.375, -.125, .125, .375):
                xy, size = ((x - .5, y + k - .07), (1, .14)) if along_x else ((x + k - .07, y - .5), (.14, 1))
                ax.add_patch(Rectangle(xy, *size, fc=PAPER, ec="none", zorder=2))
        if p.tags & {"junction", "station", "crossing"}:
            continue
        for d in p.dirs:
            dx, dy = DIRS[d]
            if len(p.dirs) == 1 and (x + y) % 3 == 0:                     # travel direction
                tip, wing = np.array([x + .2 * dx, y + .2 * dy]), .16
                ax.plot([tip[0] - wing * (dx + dy), tip[0], tip[0] - wing * (dx - dy)],
                        [tip[1] - wing * (dy + dx), tip[1], tip[1] - wing * (dy - dx)], c=PAPER, lw=1.4, zorder=2)
            side = (x - dy, y + dx)                                        # line towards the opposite lane
            q = world.places.get(side)
            if len(p.dirs) == 1 and q and len(q.dirs) == 1 and not q.tags & {"junction", "crossing"} and q.dirs != p.dirs and d in "EN":
                ox, oy = -dy * .5, dx * .5
                ax.plot([x + ox - .28 * dx, x + ox + .28 * dx], [y + oy - .28 * dy, y + oy + .28 * dy],
                        c="#b5b2a8", lw=.9, zorder=2)
    for zone in world.zones:
        x0, y0, x1, y1 = zone["rect"]
        ax.add_patch(Rectangle((x0 - .5, y0 - .5), x1 - x0 + 1, y1 - y0 + 1, fc="none", ec=SOFT, lw=1,
                               ls=(0, (2, 2)), zorder=3))
        ax.text(x0 - .35, y1 + .42, zone.get("label", zone["id"]), fontsize=ax.unit * .4, color=INK, va="top", zorder=3)
    ax.set_xlim(-.6, w - .4)
    ax.set_ylim(-.6, h - .4)
    ax.set_aspect("equal")
    ax.axis("off")


def _body(ax, x, y, a, color, label, big=False):
    if big:
        ax.add_patch(Circle((x, y), .52, fc=color, ec="none", alpha=.22, zorder=7))
    ax.add_patch(Circle((x, y), RADIUS, fc=color, ec=PAPER, lw=.9, zorder=8))
    c, s = np.cos(a), np.sin(a)
    nose = np.array([[.30, -.17], [.47, 0], [.30, .17]]) @ np.array([[c, s], [-s, c]])
    ax.add_patch(Polygon(nose + (x, y), closed=True, fc=color, ec=PAPER, lw=.7, zorder=8))
    ax.text(x, y - .02, label, color=PAPER, fontsize=ax.unit * .36, weight="bold", ha="center", va="center", zorder=9)


def _trail(ax, steps, t, t0, t1, **style):
    pts = [(s.a, s.t0) for s in steps[:1]] + [(s.b, s.t1) for s in steps]
    line = [p for p, k in pts if t0 <= k <= t1]
    if t >= t0 and steps:
        line = [p for p, k in pts if t < k <= t1]
        x, y, _ = pose({"steps": steps, "cell": steps[0].a, "heading": steps[0].heading}, t)
        line.insert(0, (x, y))
    if len(line) > 1:
        ax.plot(*zip(*line), solid_capstyle="round", solid_joinstyle="round", dash_capstyle="round", **style)


def draw_frame(ax, sim, frame, t, poses=None, everyone=True):
    """One moment. `t` is a fractional tick inside `frame`."""
    me = frame["robots"][sim.watch]
    if frame["movers"] or sim.litter:                                      # what it can see right now
        for x, y in sim.world.view(me["cell"], sim.book["sight"]):
            ax.add_patch(Rectangle((x - .5, y - .5), 1, 1, fc=EGO, ec="none", alpha=.13, zorder=2.5))
    for x, y in frame["boxes"]:                                            # solid if the robot knows, hollow if not
        known = (x, y) in frame["known"] or not sim.litter
        ax.add_patch(Rectangle((x - .32, y - .32), .64, .64, fc="#3b3a36" if known else "none", ec=PAPER if known else "#3b3a36",
                               lw=1, zorder=6))
        for sign in (1, -1):
            ax.plot([x - .2, x + .2], [y - .2 * sign, y + .2 * sign], c=PAPER if known else "#3b3a36", lw=.9, zorder=7)
    people = {tuple(map(round, m["pos"])) for m in frame["movers"].values()}
    for x, y in frame["known"]:                                            # it remembers something that is gone
        if (x, y) not in frame["boxes"] and (x, y) not in people:
            ax.add_patch(Rectangle((x - .32, y - .32), .64, .64, fc="none", ec=EGO, lw=1, ls=(0, (1.5, 1.5)), zorder=6))
    view = sim.world.view(me["cell"], sim.book["sight"])
    after = sim.log[min(frame["t"] + 1, len(sim.log) - 1)]["movers"]
    for name, m in frame["movers"].items():
        k = t - frame["t"]
        x, y = (m["pos"][i] + (after[name]["pos"][i] - m["pos"][i]) * k for i in (0, 1))
        seen, color = tuple(map(round, m["pos"])) in view, PERSON if m["kind"] == "walker" else TRUCK
        if seen and m["vel"] != (0.0, 0.0):                                # where the robot expects them to go
            ax.plot([x, x + m["vel"][0] * 3], [y, y + m["vel"][1] * 3], c=color, lw=1.6, ls=(0, (.4, 1.6)), dash_capstyle="round", zorder=6)
        if m["kind"] == "walker":
            ax.add_patch(Circle((x, y), .27, fc=color, ec=PAPER, lw=1, zorder=9, alpha=1 if seen else .5))
            ax.add_patch(Circle((x, y), .11, fc=PAPER, ec="none", zorder=10))
        else:
            dx, dy = m["vel"] if m["vel"] != (0.0, 0.0) else (1, 0)
            n = np.hypot(dx, dy)
            box = np.array([[-.45, -.32], [.3, -.32], [.3, .32], [-.45, .32]]) @ np.array([[dx, dy], [-dy, dx]]) / n
            ax.add_patch(Polygon(box + (x, y), closed=True, fc=color, ec=PAPER, lw=1, zorder=9, alpha=1 if seen else .5))
            for off in (-.18, .18):
                fork = np.array([[.3, off], [.62, off]]) @ np.array([[dx, dy], [-dy, dx]]) / n + (x, y)
                ax.plot(*fork.T, c=color, lw=1.4, zorder=9, alpha=1 if seen else .5)
    for name, r in frame["robots"].items():
        ego = name == sim.watch
        color = EGO if ego else URGENT if r["urgent"] else OTHER
        x, y, a = poses[name] if poses else pose(r, t)
        if ego or everyone:
            wide = 3.4 if ego else 1.5
            _trail(ax, r["steps"], t, r["commit"], r["end"], color=color, lw=wide * .62, ls=(0, (.4, 1.9)), zorder=4,
                   alpha=1 if ego else .75)
            _trail(ax, [s for s in r["steps"] if s.t0 < r["commit"]], t, 0, r["commit"], color=color, lw=wide, zorder=5,
                   alpha=.95 if ego else .6)
        if ego and r["goal"]:
            ax.add_patch(Rectangle((r["goal"][0] - .44, r["goal"][1] - .44), .88, .88, fc="none", ec=EGO, lw=2, zorder=7))
        _body(ax, x, y, a, color, name.lstrip("R"), ego)


SILENT = ("off_road", "someone_elses_station", "ticks", "turns", "across_lane")    # always there, never news
KINDS = {"forbid": "never", "no_stop": "never stop", "limit": "limit", "cost": "costs"}


def _mind(ax, sim, frame, columns=1):
    """Which rules shape the current plan of the watched robot."""
    ax.axis("off")
    ax.set_xlim(0, columns)
    alone = len(sim.robots) == 1
    rules = [r for r in sim.book.rules.values() if r["where"] not in SILENT
             and not (alone and "robot" in r["where"]) and (sim.movers or "people" not in r["why"] and "somebody" not in r["why"])]
    rows = -(-len(rules) // columns)
    ax.set_ylim(rows - .5, -.5)
    ax.set_title(f"Rules that shape robot {sim.watch.lstrip('R')}'s plan right now", weight="bold", fontsize=9.5, color=INK,
                 loc="left", pad=6)
    for i, r in enumerate(rules):
        x, y, on = i // rows, i % rows, r["id"] in frame["why"]
        if on:
            ax.add_patch(Rectangle((x, y - .44), .97, .88, fc="#dcebfb", ec="none"))
        ax.plot(x + .035, y, "o", ms=6, mfc=EGO if on else PAPER, mec=EGO if on else FAINT, mew=1.2)
        ax.text(x + .075, y, r["why"], color=INK if on else "#8f8f89", fontsize=8.4, va="center", weight="bold" if on else "normal")
        ax.text(x + .95, y, KINDS[next(k for k in KINDS if k in r)], color=SOFT if on else FAINT, fontsize=7, va="center", ha="right")


def looks(sim, name=None):
    """(time, reserved, total look-ahead) in seconds."""
    rows = [(f["t"], f["robots"][name or sim.watch]) for f in sim.log]
    return tuple(np.array(c) * TICK for c in zip(*((t, r["commit"] - t, r["end"] - t) for t, r in rows)))


def _horizon(ax, sim, i, first=0, last=None):
    ts, reserved, total = looks(sim)
    top, now = max(8, total[first:last].max() * 1.12), slice(first, i + 1)
    ax.fill_between(ts[now], reserved[now], step="post", color=EGO, lw=0)
    ax.fill_between(ts[now], reserved[now], total[now], step="post", color=EGO, alpha=.3, lw=0)
    ax.set_xlim(ts[first], ts[(last or len(ts)) - 1] + TICK)
    ax.set_ylim(0, top)
    ax.set_title("How far ahead it looks [s]", loc="left", fontsize=9.5, color=INK, weight="bold", pad=6)
    ax.text(1, 1.03, "dark: reserved   light: forecast", transform=ax.transAxes, ha="right", va="bottom", fontsize=7, color=SOFT)
    tidy(ax)
    ax.set_xlabel("time [s]", fontsize=7.5, color=SOFT, labelpad=1)


def tidy(ax, grid="y"):
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(FAINT)
    ax.tick_params(colors=SOFT, labelsize=7.5, length=0)
    ax.grid(axis=grid, color="#e8e8e4", lw=.7)
    ax.set_axisbelow(True)


def map_axes(fig, box, world):
    """Axes in inches: (left, bottom, width). Remembers how many points one metre is, to size labels."""
    w, h = world.size
    left, bottom, width = box
    fw, fh = fig.get_size_inches()
    ax = fig.add_axes([left / fw, bottom / fh, width / fw, width * h / w / fh])
    ax.unit = width / w * 72
    return ax


def figure(sim, i, frac=0.0, poses=None, width=10.0, first=0, last=None, dpi=100):
    w, h = sim.world.size
    stacked = w / h > 1.55
    map_w = width - .3 if stacked else width - 3.9
    map_h = map_w * h / w
    height = map_h + (2.55 if stacked else .6)
    if not stacked:
        height = max(height, 5.0)
    fig = plt.figure(figsize=(width, height), dpi=dpi, facecolor=PAPER)
    ax = map_axes(fig, (.15, height - .42 - map_h, map_w), sim.world)
    draw_world(ax, sim.world)
    frame = sim.log[i]
    draw_frame(ax, sim, frame, frame["t"] + frac, poses)
    fig.text(.16 / width, 1 - .1 / height, sim.world.name, weight="bold", fontsize=12, color=INK, va="top")
    fig.text((map_w + .13) / width, 1 - .13 / height, f"{(frame['t'] + frac) * TICK:.1f} s", fontsize=10, color=SOFT, va="top", ha="right")
    if stacked:
        mind, hor = (.16, .18, width * .6, 1.5), (width * .6 + .65, .42, width * .4 - .85, 1.26)
    else:
        left = map_w + .4
        mind, hor = (left, 2.0, 3.35, height - 2.4), (left + .15, .42, 3.15, 1.0)
    axes = [fig.add_axes([x / width, y / height, dx / width, dy / height]) for x, y, dx, dy in (mind, hor)]
    _mind(axes[0], sim, frame, 2 if stacked else 1)
    _horizon(axes[1], sim, i, first, last)
    return fig


def render(fig) -> Image.Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=PAPER)
    plt.close(fig)
    return Image.open(buf).convert("RGB")


def _job(args):
    sim, poses, frames, sub, first, last, width = args
    return [render(figure(sim, i, k / sub, poses and poses[i * sub + k], width, first, last)) for i, k in frames]


def save_gif(sim, path, poses=None, sub=6, every=2, speed=2.0, start=0.0, stop=None, width=10.0, workers=8):
    """`poses`: `sub` entries per tick from mpc.drive (None draws the raw grid motion); `speed`: times real time."""
    from concurrent.futures import ProcessPoolExecutor
    first, last = round(start / TICK), min(len(sim.log), round((stop or 1e9) / TICK))
    frames = [(i, k) for i in range(first, last) for k in range(0, sub, every)]
    sim._maps = {}
    jobs = [(sim, poses, frames[n::workers], sub, first, last, width) for n in range(workers)]
    images = [None] * len(frames)
    with ProcessPoolExecutor(workers) as pool:
        for n, part in enumerate(pool.map(_job, jobs)):
            images[n::workers] = part
    palette = images[len(images) // 2].quantize(80, dither=Image.Dither.NONE)
    images = [im.quantize(palette=palette, dither=Image.Dither.NONE) for im in images]
    ms = max(20, round(TICK * 1000 / sub * every / speed / 10) * 10)
    images[0].save(path, save_all=True, append_images=images[1:], duration=[ms] * (len(images) - 1) + [1500], loop=0, optimize=False)
    return path
