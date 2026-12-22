"""The learned driver, checked from outside. Runs in seconds; skipped where torch is not installed."""
import random

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from learn.drivers import MOVES, PACES, Driver, build, expert, name_of
from learn.judge import Judged, contacts
from learn.model import WEIGHTS, driver
from learn.observe import CHANNELS, SCALE, Eyes
from learn.train import mirror
from saplan.facts import against_lane
from saplan.rules import Rulebook
from saplan.world import load_scene

SCENE = "scenes/shared_warehouse.yaml"


def run(planner, seed=0, seconds=60, scene=SCENE, rules=None, **kw):
    sim = Judged(load_scene(scene), Rulebook(overrides=rules), seed, planner=planner, **kw)
    sim.run(seconds)
    return sim


def path(sim):
    return [f["robots"]["R1"]["cell"] for f in sim.log]


def forbidden(sim):
    return {rule: n for rule, n in sim.broken.items() if "forbid" in sim.book.rules[rule]}


def dice(sim, r):
    rng = random.Random(f"{sim.now} {sim.seed}")
    return [(m, rng.choice(PACES)) for m in rng.sample(range(len(MOVES)), len(MOVES))]


def test_it_sees_only_what_the_robot_knows():
    sim = run(None, seed=3, seconds=40)
    r, eyes = sim.robots[0], Eyes(sim.world)
    before, goal = eyes(sim, r)
    hidden = [m for m in sim.movers if m not in r.seen]
    dark = [c for c, p in sim.world.places.items() if p.dirs and c not in sim.world.view(r.cell, sim.book["sight"])
            and max(abs(c[0] - r.cell[0]), abs(c[1] - r.cell[1])) <= 10]
    assert hidden and dark
    sim.world.boxes.add(dark[0])                                               # neither of these can be known
    hidden[0].pos, hidden[0].cell, hidden[0].vel = dark[1], dark[1], (1.0, 0.0)
    after, goal2 = eyes(sim, r)
    assert (before == after).all() and (goal == goal2).all()
    r.things.add(dark[0])                                                      # once it knows, the picture changes
    noticed, _ = eyes(sim, r)
    r.seen.append(hidden[0])
    assert (noticed != before).any() and (eyes(sim, r)[0] != noticed).any()


def test_a_mirrored_building_gives_the_mirrored_picture():
    scene = load_scene(SCENE)
    h = scene["size"][1]
    roads = [dict(r, at=h - (r.get("lanes", 2)) - r["at"], walkway=-r.get("walkway", 0)) if r["axis"] == "x" else
             dict(r, span=[h - 1 - r["span"][1], h - 1 - r["span"][0]]) for r in scene["roads"]]
    for r in roads:
        if not r.get("walkway"):
            r.pop("walkway", None)
    zones = [dict(z, rect=[z["rect"][0], h - 1 - z["rect"][3], z["rect"][2], h - 1 - z["rect"][1]]) for z in scene["zones"]]
    other = dict(scene, roads=roads, zones=zones, traffic="left", stations={k: [x, h - 1 - y] for k, (x, y) in scene["stations"].items()})
    pictures = []
    for s, heading, flip in ((scene, "N", lambda y: y), (other, "S", lambda y: h - 1 - y)):
        sim = Judged(dict(s, walkers=0, forklifts=0, litter=None), seed=0)
        r = sim.robots[0]
        r.cell, r.heading, r.goal = (14, flip(5)), heading, (16, flip(6))
        r.things.add((15, flip(8)))
        pictures.append(Eyes(sim.world)(sim, r))
    (pic, goal), (pic2, goal2) = pictures
    turned, goal, move = mirror(torch.from_numpy(pic)[None], torch.from_numpy(goal)[None], torch.tensor([MOVES.index("left")]))
    assert np.allclose(turned[0], pic2) and np.allclose(goal[0], goal2) and MOVES[move[0]] == "right"
    assert pic[CHANNELS.index("known_thing")].sum() == 1 and SCALE * np.abs(pic).max() < 128


def test_moves_have_names_and_names_have_moves():
    for heading in "ENWS":
        for move in range(1, len(MOVES)):
            for pace in PACES:
                assert name_of(build((5, 5), heading, 0, move, pace), heading) == (move, pace)


def test_one_decision_at_a_time_is_no_handicap():
    """Fed with the first step of the search, driver and guard do exactly what the search does."""
    rules = path(run(None, seed=1))
    assert path(run(Driver(expert), seed=1)) == rules
    assert path(run(Driver(expert, guarded=True), seed=1)) == rules


@pytest.mark.parametrize("seed", range(3))
def test_the_guard_never_starts_a_forbidden_step(seed):
    loose = Driver(dice)
    assert forbidden(run(loose, seed)) or any(why == "floor_only" for *_, why in loose.log)      # dice do break rules ...
    guarded = run(Driver(dice, guarded=True), seed)
    assert not guarded.broken and not [c for c in contacts(guarded) if c[1] == "thing"]
    assert len(set(path(guarded))) > 5                                         # ... and the guard still lets them move
    assert not run(driver(guarded=True), seed).broken


def test_only_the_guard_follows_a_rule_that_was_changed_after_training():
    def goes_against_traffic(guarded, **rules):
        sim = run(driver(guarded), scene="scenes/detour.yaml", seconds=30, rules=rules)
        return any(against_lane(sim.world, sim.robots[0], s) for f in sim.log for s in f["robots"]["R1"]["steps"])
    changed = {"travel_direction.forbid": True}
    assert goes_against_traffic(guarded=False) and goes_against_traffic(guarded=True)     # it learned to pass the box
    assert goes_against_traffic(guarded=False, **changed)
    assert not goes_against_traffic(guarded=True, **changed)


def test_the_weights_are_small_enough_to_live_in_the_repo():
    assert WEIGHTS.stat().st_size < 5e6
