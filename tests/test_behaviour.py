"""Behaviour is checked from outside, on what was driven, not on what the planner says about itself."""
import itertools
import math
import re
from pathlib import Path

import pytest

from saplan.rules import Rulebook
from saplan.search import TICK
from saplan.sim import Simulation, pose

BODY = {"walker": 0.25, "forklift": 0.45}
ROBOT = 0.33


def path(sim, name="R1"):
    return [f["robots"][name]["cell"] for f in sim.log]


def test_the_engine_names_no_manoeuvre():
    words = re.compile(r"overtak|give.?way|detour|yield_to|evad|swerve", re.I)
    for file in ("rules.py", "search.py", "facts.py", "sim.py"):
        code = re.sub(r'"""[\s\S]*?"""|#.*', "", (Path("saplan") / file).read_text())
        assert not words.search(code), file


def drive(rules=None, traffic="right"):
    from saplan.world import load_scene
    scene = dict(load_scene("scenes/detour.yaml"), traffic=traffic)
    sim = Simulation(scene, Rulebook(overrides=rules), explain=False)
    sim.run()
    assert sim.robots[0].done == 1
    return path(sim)


def test_one_line_in_the_rulebook_changes_the_manoeuvre():
    assert (8, 3) in drive()                                                    # borrows the other lane
    far = drive({"travel_direction.forbid": True})
    assert (8, 3) not in far and any(y >= 6 for _, y in far)                    # goes round through the other aisle


def aisle_with_walkway(boxes, detour):
    roads = [{"id": "A", "axis": "x", "at": 2, "span": [0, 17], "walkway": 1}]
    if detour:
        roads += [{"id": "B", "axis": "x", "at": 8, "span": [0, 17]}, {"id": "W", "axis": "y", "at": 0, "span": [2, 9]},
                  {"id": "E", "axis": "y", "at": 16, "span": [2, 9]}]
    sim = Simulation({"name": "t", "size": [18, 11], "roads": roads, "stations": {"S": [3, 1], "G": [14, 1]},
                      "boxes": [{"at": b} for b in boxes], "robots": [{"id": "R1", "at": "S", "heading": "N", "goals": ["G"]}]}, explain=False)
    sim.run(60)
    assert sim.robots[0].done == 1
    return any(sim.world.has(c, "walkway") for c in path(sim)), sim


def test_the_walkway_is_used_only_when_nothing_else_is_left():
    both = [[8, 2], [8, 3]]
    assert not aisle_with_walkway(both[:1], detour=False)[0]                    # one lane blocked: uses the other
    assert not aisle_with_walkway(both, detour=True)[0]                         # both blocked, but there is a way round
    used, sim = aisle_with_walkway(both, detour=False)
    assert used
    on_it = [s for f in sim.log for s in f["robots"]["R1"]["steps"] if sim.world.has(s.b, "walkway")]
    assert all(s.limit <= 0.6 for s in on_it if s.a != s.b)


@pytest.mark.parametrize("kind", ["walker", "forklift"])
@pytest.mark.parametrize("at", [(10, 4), (10, 5), (10, 6)])
@pytest.mark.parametrize("look", [3.0, 5.0])
def test_somebody_who_never_leaves_does_not_stop_it_for_ever(kind, at, look):
    """Waiting must not look cheaper than passing just because the slow part lies beyond the horizon."""
    import random

    from saplan.people import Mover
    sim = Simulation({"name": "t", "size": [20, 11], "roads": [{"id": "A", "axis": "x", "at": 4, "span": [0, 19], "walkway": 1}],
                      "stations": {"S": [2, 3], "G": [17, 3]},
                      "robots": [{"id": "R1", "at": "S", "heading": "N", "goals": ["G"]}]},
                     Rulebook(overrides={"horizon.min": look}), explain=False)
    somebody = Mover("X", kind, at, random.Random(1))
    somebody.dwell = 10 ** 6
    sim.movers.append(somebody)
    sim.run(60)
    assert sim.robots[0].done == 1
    assert all(math.dist(pose(f["robots"]["R1"], f["t"])[:2], at) > ROBOT + BODY[kind] for f in sim.log)


def test_left_hand_traffic_needs_no_other_code():
    from saplan.world import load_scene
    scene = load_scene("scenes/detour.yaml")
    right, left = drive(), drive(traffic="left")
    size = scene["size"]
    assert (12, 2) in right and (12, 3) in left and size[0] == 18


def test_looks_as_far_as_the_place_requires():
    sim = Simulation("scenes/fleet_storage.yaml", explain=False)
    sim.run()
    look = {"open": [], "one lane": []}
    for f in sim.log:
        for r in f["robots"].values():
            ahead = {tag for s in r["steps"] for tag in sim.world.places[s.b].tags}
            look["one lane" if "single_lane" in ahead else "open"].append((r["end"] - f["t"]) * TICK)
    assert max(look["one lane"]) > 12 and sorted(look["open"])[len(look["open"]) // 2] <= 4


@pytest.mark.parametrize("scene", ["fleet_aisle", "fleet_junction", "fleet_storage", "fleet_warehouse"])
def test_robots_keep_apart_and_nobody_gets_stuck(scene):
    sim = Simulation(f"scenes/{scene}.yaml", explain=False)
    sim.run()
    for f in sim.log:
        for k in range(4):
            now = [pose(r, f["t"] + k / 4)[:2] for r in f["robots"].values()]
            assert all(math.dist(a, b) > 2 * ROBOT for a, b in itertools.combinations(now, 2))
        assert all(r["waited"] * TICK < 30 for r in f["robots"].values())
    assert all(r.done for r in sim.robots)


@pytest.mark.parametrize("seed", range(8))
def test_one_robot_among_people(seed):
    sim = Simulation("scenes/shared_warehouse.yaml", seed=seed, explain=False)
    sim.run(180)
    for f, g in itertools.pairwise(sim.log):
        r = f["robots"]["R1"]
        for k in range(6):
            (x, y, _), (x2, y2, _) = pose(r, f["t"] + k / 6), pose(r, f["t"] + (k + 1) / 6)
            if math.dist((x, y), (x2, y2)) < 1e-6:
                continue                                                        # standing still is the safe state
            assert all(math.dist((x, y), b) > ROBOT + 0.3 for b in f["boxes"])
            for name, m in f["movers"].items():
                p = [a + (b - a) * k / 6 for a, b in zip(m["pos"], g["movers"][name]["pos"])]
                assert math.dist((x, y), p) > ROBOT + BODY[m["kind"]], (f["t"], name)
        assert r["waited"] * TICK <= 60
    assert sim.robots[0].done >= 2


@pytest.mark.parametrize("aisle, road, side", list(itertools.product((9, 10), (4, 5), (-1, 1))))
def test_somebody_half_hidden_by_a_corner_is_seen(aisle, road, side):
    """Somebody stops at the edge of a crossing: the centre is behind the rack, the shoulder is not."""
    import random

    from saplan.people import Mover
    sim = Simulation({"name": "t", "size": [20, 20], "roads": [
                          {"id": "A", "axis": "x", "at": road, "span": [0, 19], "walkway": 1},
                          {"id": "B", "axis": "x", "at": 14, "span": [0, 19]},
                          {"id": "C", "axis": "y", "at": aisle, "span": [road, 15], "lanes": 1}],
                      "stations": {"S": [2, 13], "G": [2, road - 1]},
                      "robots": [{"id": "R1", "at": "S", "heading": "N", "goals": ["G"]}]}, explain=False)
    somebody = Mover("P", "walker", (aisle + side, road + 2), random.Random(1))
    somebody.pos = (aisle + .51 * side, road + 2.0)
    somebody.dwell = 10 ** 6
    sim.movers.append(somebody)
    sim.run(40)
    assert min(math.dist(pose(f["robots"]["R1"], f["t"])[:2], somebody.pos) for f in sim.log) > ROBOT + BODY["walker"]


def test_a_forklift_does_not_turn_into_a_robot_that_stands_halfway():
    import random

    from saplan.people import Mover
    sim = Simulation("scenes/shared_warehouse.yaml", seed=0, explain=False)
    truck, robot = Mover("F", "forklift", (27, 14), random.Random(1)), (26.0, 13.25)
    truck.path = [(26, 14)]
    for _ in range(4):
        truck.step(sim.world, [robot], [], TICK)
        assert math.dist(truck.pos, robot) > ROBOT + BODY["forklift"]


def forbidden_waits(sim):
    """Seconds spent standing where the rules say `no_stop`."""
    seconds = 0
    for f in sim.log:
        r = f["robots"]["R1"]
        halfway = any(s.t0 < f["t"] < s.t1 for s in r["steps"])
        seconds += TICK * bool(r["waited"] and not halfway and not sim.book.may_stop(sim.world, r["cell"], r["heading"]))
    return seconds


@pytest.mark.parametrize("seed", range(3))
def test_it_only_waits_where_waiting_is_allowed(seed):
    from saplan.world import load_scene
    scene = load_scene("scenes/shared_warehouse.yaml")
    crowded = Simulation(scene, seed=seed, explain=False)
    crowded.run(180)
    assert forbidden_waits(crowded) <= 12                                       # people may leave it no choice, briefly
    empty = Simulation(dict(scene, walkers=0, forklifts=0, litter=None), seed=seed, explain=False)
    empty.run(180)
    assert forbidden_waits(empty) == 0


def test_what_happens_to_the_robot_does_not_depend_on_what_it_does():
    a, b = (Simulation("scenes/shared_warehouse.yaml", Rulebook(overrides=o), seed=1, explain=False) for o in (None, {"speed": 0.8}))
    assert a.dice.random() == b.dice.random() and [m.pos for m in a.movers] == [m.pos for m in b.movers]


def test_it_slows_down_before_every_crossing_even_if_nobody_is_there():
    from saplan.world import load_scene
    scene = dict(load_scene("scenes/shared_warehouse.yaml"), walkers=0, forklifts=0, litter=None)
    sim = Simulation(scene, seed=0, explain=False)
    sim.run(180)
    steps = {s.t0: s for f in sim.log for s in f["robots"]["R1"]["steps"][:1] if s.t0 == f["t"]}.values()
    onto = [s for s in steps if sim.world.has(s.b, "crossing") and not sim.world.has(s.a, "crossing")]
    assert len(onto) >= 5 and any(not sim.world.has(s.b, "blind") for s in onto)     # not only where a blind corner says so anyway
    assert all(s.limit <= 0.8 for s in onto)
    assert any(s.limit > 0.8 for s in steps)                                    # and only there: elsewhere it drives at full speed
