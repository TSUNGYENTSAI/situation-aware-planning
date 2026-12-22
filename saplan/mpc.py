"""Turns the reserved part of a plan into smooth motion of a real (unicycle) robot.

One optimal control problem, always the same. The situation enters only through its numbers, stage by stage:

    corridor     the floor cells this robot owns at that moment
    speed limit  what the rules say there
    length       as far as the plan is reserved (1.5 s in an open aisle, longer in a one-lane aisle)
    end          standing still inside its own space

So there is no "follow mode" or "junction mode", only constraints that are switched by where and when.
"""
from __future__ import annotations

import casadi as ca
import numpy as np

from .search import TICK
from .sim import pose
from .world import World

DT = 0.25                                  # [s]
RADIUS = 0.33                              # round robot [m]
V_ACC, W_MAX, W_ACC = 2.0, 2.6, 12.0       # [m/s2], [rad/s], [rad/s2]
LENGTHS = (8, 12, 16, 24, 32)              # solver sizes; the needed length is rounded up to one of these
_solvers: dict = {}


def _motion(x, u, h):
    mid = x[2] + h * u[1] / 2
    return ca.vertcat(x[0] + h * u[0] * ca.cos(mid), x[1] + h * u[0] * ca.sin(mid), x[2] + h * u[1])


def _solver(n):
    if n in _solvers:
        return _solvers[n]
    o = ca.Opti()
    x, u, slack = o.variable(3, n + 1), o.variable(2, n), o.variable(n)
    x0, u0, ref = o.parameter(3), o.parameter(2), o.parameter(3, n)
    low, high, vmax = o.parameter(2, n), o.parameter(2, n), o.parameter(n)
    o.subject_to(x[:, 0] == x0)
    cost = 0
    for k in range(n):
        o.subject_to(x[:, k + 1] == _motion(x[:, k], u[:, k], DT))
        o.subject_to(o.bounded(0, u[0, k], vmax[k]))
        o.subject_to(o.bounded(-W_MAX, u[1, k], W_MAX))
        du = u[:, k] - (u[:, k - 1] if k else u0)
        o.subject_to(o.bounded(-V_ACC * DT, du[0], V_ACC * DT))
        o.subject_to(o.bounded(-W_ACC * DT, du[1], W_ACC * DT))
        o.subject_to(low[:, k] - slack[k] <= x[:2, k + 1])
        o.subject_to(x[:2, k + 1] <= high[:, k] + slack[k])
        cost += 6 * ca.sumsqr(x[:2, k + 1] - ref[:2, k]) + 0.4 * (1 - ca.cos(x[2, k + 1] - ref[2, k]))
        cost += 0.02 * u[1, k] ** 2 + 0.05 * du[0] ** 2 + 0.01 * du[1] ** 2
    o.subject_to(slack >= 0)
    o.subject_to(u[0, n - 1] == 0)
    o.minimize(cost + 300 * ca.sum1(slack))
    o.solver("ipopt", {"print_time": 0}, {"print_level": 0, "sb": "yes", "max_iter": 120, "tol": 1e-4})
    _solvers[n] = (o, x, u, slack, x0, u0, ref, low, high, vmax)
    return _solvers[n]


def situation(world: World, limit, robot: dict, now, n):
    """Per-stage numbers for the controller, read off the reserved plan."""
    steps = [s for s in robot["steps"] if s.t0 < robot["commit"]]
    rest = {"steps": steps, "cell": steps[-1].b, "heading": steps[-1].heading} if steps else dict(robot, steps=[])
    ref, low, high, vmax = np.zeros((3, n)), np.zeros((2, n)), np.zeros((2, n)), np.zeros(n)
    for k in range(n):
        t = now + (k + 1) * DT / TICK
        step = next((s for s in steps if s.t0 <= t < s.t1), None)
        cells = step.cells if step else (rest["cell"],)
        ref[:, k] = pose(rest, t)
        low[:, k] = np.min(cells, axis=0) - .5 + RADIUS
        high[:, k] = np.max(cells, axis=0) + .5 - RADIUS
        vmax[k] = min(world.places[c].speed or limit for c in cells)
    return ref, low, high, vmax


def track(scene: dict, limit: float, log: list, name: str, sub: int = 6):
    """Drive robot `name` along the plans it published. Returns poses at `sub` moments per tick, plus statistics."""
    world, out, stats = World(scene), [], {"slack": 0.0, "failed": 0, "solves": 0, "length": []}
    first = log[0]["robots"][name]
    x, u, guess = np.array(pose(dict(first, steps=[]), 0)), np.zeros(2), None
    for frame in log:
        robot, now = frame["robots"][name], frame["t"]
        need = (robot["commit"] - now) * TICK / DT + 2
        n = next((m for m in LENGTHS if m >= need), LENGTHS[-1])
        ref, low, high, vmax = situation(world, limit, robot, now, n)
        idle = not any(s.a != s.b for s in robot["steps"][:3]) and abs(u).max() < 1e-3
        if idle and np.hypot(*(x[:2] - ref[:2, 0])) < .05 and np.cos(x[2] - ref[2, 0]) > .99:
            inputs = np.zeros((2, 2))
        else:
            o, X, U, slack, *params = _solver(n)
            for par, value in zip(params, (x, u, ref, low, high, vmax)):
                o.set_value(par, value)
            turn = np.unwrap(np.r_[x[2], ref[2]])
            o.set_initial(X, np.c_[x, np.vstack([ref[:2], turn[1:]])])
            o.set_initial(U, 0.1)
            o.set_initial(slack, 0)
            stats["solves"] += 1
            stats["length"].append((now, n * DT))
            try:
                sol = o.solve()
                inputs, guess = sol.value(U), sol.value(U)
                stats["slack"] = max(stats["slack"], float(np.max(sol.value(slack))))
            except RuntimeError:                            # brake along the last good solution
                stats["failed"] += 1
                inputs = np.zeros((2, 2)) if guess is None else guess[:, 2:]
        for i in range(sub):
            out.append(tuple(x))
            u = inputs[:, min(int(i * TICK / sub / DT), inputs.shape[1] - 1)]
            x = np.array(_motion(x, u, TICK / sub)).ravel()
    return out, stats


def _job(args):
    return track(*args)


def drive(sim, sub: int = 6, workers: int = 6) -> tuple[list[dict], dict]:
    """All robots, in parallel. Returns a list of {robot: pose}, `sub` entries per tick."""
    from concurrent.futures import ProcessPoolExecutor
    names = [r.name for r in sim.robots]
    log = [{"t": f["t"], "robots": f["robots"]} for f in sim.log]
    with ProcessPoolExecutor(workers) as pool:
        done = list(pool.map(_job, [(sim.scene, sim.book["speed"], log, n, sub) for n in names]))
    poses = [dict(zip(names, row)) for row in zip(*(p for p, _ in done))]
    return poses, {n: s for n, (_, s) in zip(names, done)}
