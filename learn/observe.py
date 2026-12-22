"""What the learned driver gets to see: a small picture of the floor around the robot, turned so that it always looks up.

Everything in it is something the robot knows: the building, the things it has noticed (`sim.known`), and the people it
can see right now. Nothing here looks at `world.boxes` or at somebody out of sight (tests/test_learn.py checks that).

The goal enters the way a satnav would give it: how much closer to the goal each cell is, measured over bare floor.
That measure knows racks, but no lanes, rules, things or people.
"""
from __future__ import annotations

import math
from collections import deque

import numpy as np

from saplan.world import BACK, DIRS, LEFT, RIGHT

R = 10                                              # [m] the picture is (2R + 1) x (2R + 1) cells
PLACES = ("junction", "single_lane", "walkway", "crossing", "blind", "station")
CHANNELS = ("floor", "lane_ahead", "lane_left", "lane_back", "lane_right", *PLACES, "slow_zone",
            "my_goal", "known_thing", "walker", "forklift", "speed_ahead", "speed_left", "closer_to_goal")
SCALE = 64                                          # pictures are stored as int8
_AT = CHANNELS.index
_AHEAD, _ACROSS = np.meshgrid(np.arange(R, -R - 1, -1), np.arange(R, -R - 1, -1), indexing="ij")


def visible(sim, r):
    """The people this robot can see now; the same test as Simulation._look."""
    view = sim.world.view(r.cell, sim.book["sight"])
    return [m for m in sim.movers if m.cell in view or tuple(map(round, m.pos)) in view]


def floor_distance(world, goal) -> dict:
    """Metres over bare floor to the goal, for every cell."""
    far, todo = {goal: 0}, deque([goal])
    while todo:
        x, y = c = todo.popleft()
        if c != goal and world.has(c, "station"):
            continue                                # you can be in a station, but not drive through it
        for dx, dy in DIRS.values():
            q = (x + dx, y + dy)
            if q in world.places and q not in far:
                far[q] = far[c] + 1
                todo.append(q)
    return far


class Eyes:
    """Makes the pictures for one simulation; remembers what does not change."""

    def __init__(self, world):
        w, h = world.size
        self.world, self._far = world, {}
        self.map = np.zeros((5 + len(PLACES) + 1, w + 2 * R, h + 2 * R), np.float32)      # floor, E N W S, places, zone
        for (x, y), p in world.places.items():
            at = self.map[:, x + R, y + R]
            at[0] = 1
            at[1:5] = [d in p.dirs for d in DIRS]
            at[5:-1] = [tag in p.tags for tag in PLACES]
            at[-1] = p.speed is not None

    def distance(self, goal):
        if goal not in self._far:
            far, grid = floor_distance(self.world, goal), np.full(self.map.shape[1:], np.inf, np.float32)
            for (x, y), d in far.items():
                grid[x + R, y + R] = d
            self._far[goal] = far, grid
        return self._far[goal]

    def __call__(self, sim, r):
        """(picture [channel, ahead, across], goal vector [ahead, left, distance])"""
        (x0, y0), h = r.cell, r.heading
        (hx, hy), (lx, ly) = DIRS[h], DIRS[LEFT[h]]
        xs, ys = x0 + R + _AHEAD * hx + _ACROSS * lx, y0 + R + _AHEAD * hy + _ACROSS * ly
        pic = np.zeros((len(CHANNELS), 2 * R + 1, 2 * R + 1), np.float32)
        turned = [0] + [1 + list(DIRS).index(d) for d in (h, LEFT[h], BACK[h], RIGHT[h])]
        pic[:5] = self.map[turned][:, xs, ys]
        pic[5:5 + self.map.shape[0] - 5] = self.map[5:, xs, ys]

        def ego(x, y):
            dx, dy = x - x0, y - y0
            return R - (dx * hx + dy * hy), R - (dx * lx + dy * ly)

        def mark(channel, x, y, value=1.0):
            i, j = map(round, ego(x, y))
            if 0 <= i <= 2 * R and 0 <= j <= 2 * R:
                pic[_AT(channel), i, j] = value

        for x, y in r.things:
            mark("known_thing", x, y)
        for m in visible(sim, r):
            i, j = ego(*m.pos)
            for a in (math.floor(i), math.floor(i) + 1):          # spread over the cells it covers
                for b in (math.floor(j), math.floor(j) + 1):
                    if 0 <= a <= 2 * R and 0 <= b <= 2 * R:
                        pic[_AT(m.kind), a, b] = max(pic[_AT(m.kind), a, b], (1 - abs(i - a)) * (1 - abs(j - b)))
            mark("speed_ahead", *m.pos, value=m.vel[0] * hx + m.vel[1] * hy)
            mark("speed_left", *m.pos, value=m.vel[0] * lx + m.vel[1] * ly)
        mark("my_goal", *r.goal)
        far, grid = self.distance(r.goal)
        pic[-1] = np.clip((far[r.cell] - grid[xs, ys]) / R, -1, 1)
        gx, gy = r.goal[0] - x0, r.goal[1] - y0
        n = math.hypot(gx, gy) or 1.0
        return pic, np.array([(gx * hx + gy * hy) / n, (gx * lx + gy * ly) / n, min(n / 20, 2)], np.float32)
