"""Semantic world model: a warehouse described by what places *mean*, not only where they are.

A scene file declares roads, zones and stations. Everything relational is derived from that geometry and never
typed in: which way a lane runs, where junctions and pedestrian crossings are, which aisles are one lane wide but
used both ways, what can be seen from where, and at which corners somebody could step out unseen.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import yaml

Cell = tuple[int, int]
DIRS: dict[str, Cell] = {"E": (1, 0), "N": (0, 1), "W": (-1, 0), "S": (0, -1)}
LEFT = {"E": "N", "N": "W", "W": "S", "S": "E"}
RIGHT = {v: k for k, v in LEFT.items()}
BACK = {d: LEFT[LEFT[d]] for d in DIRS}


@dataclass
class Place:
    """What one 1 m x 1 m floor cell means."""
    dirs: set[str] = field(default_factory=set)    # allowed travel directions
    roads: set[str] = field(default_factory=set)
    tags: set[str] = field(default_factory=set)    # main, junction, single_lane, walkway, crossing, blind, station
    speed: float | None = None                     # zone speed limit [m/s]
    crossing: int | None = None                    # which pedestrian crossing this cell belongs to


class World:
    def __init__(self, scene: dict):
        self.name = scene["name"]
        self.size = tuple(scene["size"])
        self.traffic = scene.get("traffic", "right")
        self.places: dict[Cell, Place] = {}
        self.stations = {k: tuple(v) for k, v in scene.get("stations", {}).items()}
        self.zones = scene.get("zones", [])
        self.boxes: set[Cell] = set()              # what is really there; robots only know what they have seen
        self._seen_from: dict = {}
        axes: dict[Cell, set[str]] = {}
        walk: set[Cell] = set()
        for road in scene["roads"]:
            walk |= set(self._walkway(road))
            for cell, dirs in self._lanes(road):
                p = self.places.setdefault(cell, Place())
                p.dirs |= dirs
                p.roads.add(road["id"])
                axes.setdefault(cell, set()).add(road["axis"])
                if road.get("main"):
                    p.tags.add("main")
                if len(dirs) == 2:
                    p.tags.add("single_lane")
        for cell, ax in axes.items():
            if len(ax) == 2:
                self.places[cell].tags = (self.places[cell].tags - {"single_lane"}) | {"junction"}
        for cell in walk:
            p = self.places.setdefault(cell, Place())
            p.tags = p.tags - {"junction", "single_lane"} | {"crossing"} if p.dirs else {"walkway"}
        self._number_crossings()
        for zone in self.zones:
            for cell in self.zone_cells(zone):
                if cell in self.places:
                    self.places[cell].tags |= {zone["kind"], zone["id"]}
                    self.places[cell].speed = zone.get("speed", self.places[cell].speed)
        for cell in self.stations.values():
            self.places[cell] = Place(tags={"station"})
        for cell, p in self.places.items():
            if p.dirs and any(q in self.places and not self.has(q, "station") and not self.sees(cell, q)
                              for q in self._around(cell, 2)):
                p.tags.add("blind")

    def _lanes(self, road):
        """Yield (cell, allowed directions). Which lane runs which way follows from the traffic side."""
        (lo, hi), at, along_x = road["span"], road["at"], road["axis"] == "x"
        first, second = ("E", "W") if along_x else ("S", "N")
        if self.traffic == "left":
            first, second = second, first
        for i in range(lo, hi + 1):
            if road.get("lanes", 2) == 2:
                rows = [(at, {first}), (at + 1, {second})]
            else:
                rows = [(at, {road["one_way"]} if "one_way" in road else {first, second})]
            for j, dirs in rows:
                yield ((i, j) if along_x else (j, i)), dirs

    @staticmethod
    def _walkway(road):
        """The strip next to the lanes that belongs to people: `walkway: 1` above / right, `-1` below / left."""
        if "walkway" in road:
            j = road["at"] + (road.get("lanes", 2) if road["walkway"] > 0 else -1)
            for i in range(road["span"][0], road["span"][1] + 1):
                yield (i, j) if road["axis"] == "x" else (j, i)

    def _number_crossings(self):
        todo, number = {c for c, p in self.places.items() if "crossing" in p.tags}, 0
        while todo:
            group = [todo.pop()]
            for x, y in group:
                self.places[x, y].crossing = number
                near = {(x + dx, y + dy) for dx, dy in DIRS.values()} & todo
                todo -= near
                group += near
            number += 1

    @staticmethod
    def _around(cell, r):
        return [(cell[0] + dx, cell[1] + dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)]

    def sees(self, a: Cell, b: Cell) -> bool:
        """Is the straight line from a to b free of racks? A line that only touches a corner is free."""
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = 4 * max(abs(dx), abs(dy), 1)
        return any(all((math.floor(a[0] + dx * i / n + .5 - side * dy), math.floor(a[1] + dy * i / n + .5 + side * dx)) in self.places
                       for i in range(n + 1)) for side in (1e-6, -1e-6))

    def view(self, cell: Cell, reach: float) -> frozenset:
        """All floor cells visible from `cell`."""
        if cell not in self._seen_from:
            r = int(reach)
            self._seen_from[cell] = frozenset(
                q for q in self._around(cell, r) if q in self.places
                and (q[0] - cell[0]) ** 2 + (q[1] - cell[1]) ** 2 <= reach ** 2 and self.sees(cell, q))
        return self._seen_from[cell]

    @staticmethod
    def zone_cells(zone):
        x0, y0, x1, y1 = zone["rect"]
        return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]

    def has(self, cell: Cell, tag: str) -> bool:
        p = self.places.get(cell)
        return p is not None and tag in p.tags


def load_scene(path: str | Path) -> dict:
    return yaml.safe_load(Path(path).read_text())
