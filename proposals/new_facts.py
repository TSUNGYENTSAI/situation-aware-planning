"""Facts that a proposal needs and the engine does not have yet. If the proposal is accepted, they move to saplan/facts.py."""
from saplan.facts import place, static


@static
def in_narrow_aisle(w, me, s):
    return any(w.has(c, "single_lane") for c in s.cells[1:])


@place
def on_main_road(w, cell, heading):
    return w.has(cell, "main")


@static
def onto_a_crossing(w, me, s):
    return w.has(s.b, "crossing") and not w.has(s.a, "crossing")
