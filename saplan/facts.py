"""Facts about the world that rules may refer to by name.

Each fact looks at one candidate step and returns how strongly it holds (0 = not at all). A fact never
decides anything and never names a manoeuvre; what follows from it is written in rulebook.yaml.

`static` facts depend only on the map, so the engine caches them. `moving` facts depend on time.
"""
from __future__ import annotations

from .world import BACK, LEFT, RIGHT

STATIC, MOVING, PLACE, PRIORITY = {}, {}, {}, {}


def _into(table):
    return lambda fn: table.setdefault(fn.__name__, fn)


static, moving, place, priority = map(_into, (STATIC, MOVING, PLACE, PRIORITY))


# ---- about a step, map only ---------------------------------------------------------------------------
@static
def off_road(w, me, s):
    return any(c not in w.places for c in s.cells)

@static
def thing_there(w, me, s):
    return any(c in me.things for c in s.cells[1:])

@static
def someone_elses_station(w, me, s):
    return any(w.has(c, "station") and c != me.goal for c in s.cells[1:])

@static
def in_speed_zone(w, me, s):
    return min((w.places[c].speed for c in s.cells if w.places[c].speed), default=0)

@static
def on_walkway(w, me, s):
    return s.a != s.b and any(w.has(c, "walkway") for c in s.cells[1:])

@static
def at_blind_corner(w, me, s):
    return w.has(s.b, "blind")

@static
def onto_a_crossing(w, me, s):
    return w.has(s.b, "crossing") and not w.has(s.a, "crossing")

@static
def against_lane(w, me, s):
    dirs = w.places[s.b].dirs
    return s.a != s.b and BACK[s.heading] in dirs and s.heading not in dirs

@static
def across_lane(w, me, s):
    dirs = w.places[s.b].dirs
    return s.a != s.b and bool(dirs) and (len(s.cells) > 2 or not dirs & {s.heading, BACK[s.heading]})

@static
def turns(w, me, s):
    return s.turned

@static
def ticks(w, me, s):
    return s.t1 - s.t0


# ---- about a step, depends on who is where when ---------------------------------------------------------
@moving
def held_by_robot(shared, me, s):
    return shared.held(me, s)

@moving
def promised_to_robot_with_priority(shared, me, s):
    return shared.promised(me, s)

@moving
def person_there(shared, me, s):
    return me.outlook.in_the_way(s)

@moving
def person_close(shared, me, s):
    return me.outlook.near(s)

@moving
def crossing_in_use(shared, me, s):
    return any(s.t0 < me.outlook.crossing.get(shared.world.places[c].crossing, 0) for c in s.cells[1:])


# ---- about standing somewhere, with a heading -----------------------------------------------------------
@place
def in_junction(w, cell, heading):
    return w.has(cell, "junction")

@place
def in_single_lane(w, cell, heading):
    return w.has(cell, "single_lane")

@place
def in_crossing(w, cell, heading):
    return w.has(cell, "crossing") or w.has(cell, "walkway")

@place
def facing_traffic(w, cell, heading):
    dirs = w.places[cell].dirs
    return bool(dirs) and heading not in dirs


# ---- about a pair of robots: +1 if a goes before b, -1 if after, 0 if this fact cannot tell ---------------
def _sign(x, y):
    return (x > y) - (x < y)

@priority
def urgent(w, a, b):
    return _sign(a.urgent, b.urgent)

@priority
def waited_longer(w, a, b):
    return _sign(a.patience_used, b.patience_used)

@priority
def ahead(w, a, b):
    def leads(p, q):
        dx, dy = p.cell[0] - q.cell[0], p.cell[1] - q.cell[1]
        hx, hy = {"E": (1, 0), "N": (0, 1), "W": (-1, 0), "S": (0, -1)}[q.heading]
        return p.heading == q.heading and dx * hx + dy * hy > 0 and dx * hy == dy * hx
    return leads(a, b) - leads(b, a)

@priority
def on_main_road(w, a, b):
    return _sign(w.has(a.cell, "main"), w.has(b.cell, "main"))

@priority
def from_priority_side(w, a, b):
    """Traffic from the right goes first where people drive on the right, and mirrored otherwise."""
    side = LEFT if w.traffic == "right" else RIGHT
    return (a.heading == side[b.heading]) - (b.heading == side[a.heading])

@priority
def name(w, a, b):
    return _sign(b.name, a.name)
