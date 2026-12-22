"""The warehouse floor as one small SVG group. Colours are CSS classes, so that the page decides about light and dark."""
from __future__ import annotations

from html import escape
from itertools import groupby

from ..world import DIRS

KINDS = (("walkway", "walk"), ("junction", "junc"), ("single_lane", "narrow"), ("main", "main"))


def _kind(world, cell):
    p = world.places.get(cell)
    return "rack" if p is None else next((name for tag, name in KINDS if tag in p.tags), "floor")


def svg(world, mark=()) -> str:
    """One unit is one metre, y points down. `mark`: names of stations to point out."""
    w, h = world.size
    out = [f'<rect x="-.5" y="-.5" width="{w}" height="{h}" class="rack"/>']
    for y in range(h):                                              # runs of equal floor as one rectangle each
        for kind, run in groupby(range(w), lambda x: _kind(world, (x, y))):
            run = list(run)
            if kind != "rack":
                out.append(f'<rect x="{run[0] - .52}" y="{h - 1.52 - y}" width="{len(run) + .04}" height="1.04" class="{kind}"/>')
    bays = "".join(f"M{x - .42:.2f} {h - 1.42 - y:.2f}h.84v.84h-.84z" for x in range(w) for y in range(h) if (x, y) not in world.places)
    arrows, lines, zebra, stations = [], [], [], []
    for (x, y), p in sorted(world.places.items()):
        v = h - 1 - y
        if "station" in p.tags:
            stations.append(f"M{x - .38:.2f} {v - .38:.2f}h.76v.76h-.76z")
        elif "crossing" in p.tags:
            for k in (-.375, -.125, .125, .375):
                zebra.append(f"M{x - .5} {v + k - .07:.3f}h1v.14h-1z" if p.dirs <= {"E", "W"} else f"M{x + k - .07:.3f} {v - .5}h.14v1h-.14z")
        elif len(p.dirs) == 1 and "junction" not in p.tags:
            (dx, dy), = (DIRS[d] for d in p.dirs)
            if (x + y) % 3 == 0:                                    # which way the lane runs
                tx, ty = x + .2 * dx, v - .2 * dy
                arrows.append(f"M{tx - .16 * (dx + dy):.2f} {ty + .16 * (dy - dx):.2f}L{tx:.2f} {ty:.2f}L{tx - .16 * (dx - dy):.2f} {ty + .16 * (dy + dx):.2f}")
            q = world.places.get((x - dy, y + dx))                  # the line between the two lanes
            if (dx, dy) in (DIRS["E"], DIRS["N"]) and q and len(q.dirs) == 1 and q.dirs != p.dirs and not q.tags & {"junction", "crossing"}:
                ox, oy = x - dy * .5, v - dx * .5
                lines.append(f"M{ox - .28 * dx:.2f} {oy - .28 * dy:.2f}l{.56 * dx:.2f} {.56 * dy:.2f}")
    out += [f'<path d="{bays}" class="bay"/>', f'<path d="{"".join(zebra)}" class="zebra"/>', f'<path d="{"".join(arrows)}" class="arrow"/>',
            f'<path d="{"".join(lines)}" class="middle"/>', f'<path d="{"".join(stations)}" class="station"/>']
    for zone in world.zones:
        x0, y0, x1, y1 = zone["rect"]
        out.append(f'<rect x="{x0 - .5}" y="{h - 1.5 - y1}" width="{x1 - x0 + 1}" height="{y1 - y0 + 1}" class="zone"/>')
    for name, (x, y) in world.stations.items():
        if name in mark:
            out.append(f'<rect x="{x - .5}" y="{h - 1.5 - y}" width="1" height="1" class="lost"/>'
                       f'<text x="{x}" y="{h - .72 - y}" class="lostname">{escape(name)}</text>')
    return "".join(out)
