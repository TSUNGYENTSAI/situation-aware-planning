"""Random warehouses to train in, in the same scene format as scenes/*.yaml."""
from __future__ import annotations

import math
import random

from saplan.world import World

MOST_WALKERS = 12           # never more people than this in training; the "busier" test has more


def random_scene(seed) -> dict:
    """Two or three main roads, aisles between them, stations along the aisles, a few people and things."""
    rng = random.Random(f"building {seed}")
    while True:
        scene = _draw(rng)
        world = World(scene)
        spots = [c for c in _beside_a_lane(world) if rng.random() < .5]
        rng.shuffle(spots)
        stations = {}
        for c in spots:
            if len(stations) < 14 and all(abs(c[0] - q[0]) + abs(c[1] - q[1]) > 3 for q in stations.values()):
                stations[f"S{len(stations)}"] = list(c)
        if not any("walkway" in p.tags and math.dist(c, stations.get("S0", c)) > 6 for c, p in world.places.items()):
            scene["walkers"] = 0                                               # people start on a walkway, away from the robot
        if len(stations) >= 6:
            return dict(scene, stations=stations, robots=[{"id": "R1", "at": "S0", "heading": rng.choice("ENWS"), "roam": "S"}])


def _draw(rng):
    along, floors = rng.randint(24, 42), rng.choice((1, 2, 2))
    mains, at = [], rng.randint(1, 2)
    for _ in range(floors + 1):
        mains.append(at)
        at += rng.randint(8, 11)
    across, roads = mains[-1] + 4, []

    def road(axis, at, span, lanes=2, main=False, walkway=0):
        r = {"id": f"{'main' if main else 'aisle'} {len(roads)}", "axis": axis, "at": at, "span": span, "lanes": lanes, "main": main}
        roads.append(dict(r, walkway=walkway) if walkway else r)

    for i, m in enumerate(mains):
        road("x", m, [0, along - 1], 2, True, rng.choice((0, 1, -1) if 0 < i < floors else (0, 1) if i == 0 else (0, -1)))
    ends = [0, along - 2] + ([rng.randint(12, along - 14)] if along > 32 and rng.random() < .7 else [])
    for x in ends:
        road("y", x, [mains[0], mains[-1] + 1], 2, True, rng.choice((0, 1)) if x not in (0, along - 2) else 0)
    for low, high in zip(mains, mains[1:]):
        x = rng.randint(4, 6)
        while x < along - 6:
            lanes = rng.choice((1, 2))
            if all(abs(x - e) > 3 for e in ends):
                road("y", x, [low, high + 1], lanes, walkway=1 if lanes == 2 and rng.random() < .15 else 0)
            x += lanes + rng.randint(2, 5)
    zones = []
    if rng.random() < .6:
        x, m = rng.randint(2, along - 12), rng.choice(mains)
        zones.append({"id": "Z1", "kind": "slow", "label": "slow zone", "rect": [x, m, x + rng.randint(5, 9), m + 1], "speed": 0.6})
    scene = {"name": "random", "size": [along, across], "service": 1, "roads": roads, "zones": zones,
             "walkers": rng.randint(0, MOST_WALKERS), "forklifts": rng.randint(0, 3),
             "litter": {"every": rng.choice((3, 6)), "last": [30, 80], "most": rng.randint(4, 14)}}
    return _turn(scene) if rng.random() < .5 else scene


def _turn(scene):
    """The same building with x and y swapped. Lanes still follow the traffic side, so it is not a mere rotation."""
    (w, h), swap = scene["size"], {"x": "y", "y": "x"}
    return dict(scene, size=[h, w], roads=[dict(r, axis=swap[r["axis"]]) for r in scene["roads"]],
                zones=[dict(z, rect=[z["rect"][i] for i in (1, 0, 3, 2)]) for z in scene["zones"]])


def _beside_a_lane(world):
    """Rack cells next to exactly one plain lane cell: places where a station makes sense."""
    w, h = world.size
    for x in range(w):
        for y in range(h):
            near = [q for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if q in world.places]
            if (x, y) not in world.places and len(near) == 1 and world.places[near[0]].dirs \
                    and not world.places[near[0]].tags & {"junction", "crossing"}:
                yield x, y
