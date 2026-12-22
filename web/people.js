// Everybody who does not follow the rulebook: people on foot and human-driven forklifts.
// A port of saplan/people.py, plus what the playground adds: being dragged around, and walking a given path.
"use strict";

const PREDICT = 8;      // ticks a moving person is extrapolated; after that we admit we do not know
const MARGIN = 0.04;    // [m] added to a body; a forklift in the middle of its lane must not spill into the next one
const CLOSE = 1.6;      // [m] what counts as close to somebody
// gap / side: how much room it keeps ahead / beside itself, from centre to centre
const KINDS = { walker: { speed: 1.1, body: 0.25, gap: 0.9, side: 0.75 }, forklift: { speed: 1.0, body: 0.45, gap: 2.4, side: 0.9 } };

/** The floor cells a body is in. Whoever sees one of them sees somebody. */
const bodyCells = (world, [x, y], b) => [[x, y], [x + b, y], [x - b, y], [x, y + b], [x, y - b]].map(p => world.at(p));

/** Repeatable dice. */
class Dice {
  constructor(seed) { this.state = seed >>> 0; }
  random() {
    this.state = this.state + 0x6D2B79F5 >>> 0;
    let t = this.state;
    t = Math.imul(t ^ t >>> 15, t | 1);
    t ^= t + Math.imul(t ^ t >>> 7, t | 61);
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  }
  uniform(lo, hi) { return lo + (hi - lo) * this.random(); }
  int(lo, hi) { return lo + Math.floor(this.random() * (hi - lo + 1)); }
  choice(list) { return list[Math.floor(this.random() * list.length)]; }
}

class Mover {
  constructor(world, name, kind, cell, dice) {
    Object.assign(this, { name, kind, cell, dice, body: KINDS[kind].body, gap: KINDS[kind].gap, side: KINDS[kind].side });
    this.pos = this.was = world.xy(cell);      // where it is at the end and at the start of the current tick
    this.vel = [0, 0];
    this.facing = [1, 0];
    this.path = [];
    this.speed = KINDS[kind].speed * dice.uniform(0.8, 1.15);
    this.dwell = this.blocked = this.still = 0;
    this.held = false;                         // somebody is dragging it
    this.beat = null;                          // {path, near, within}: walk this path when the robot comes near, then back
  }

  /** Where it is part of the way through the current tick. */
  during(frac) { return this.held ? this.pos : [0, 1].map(i => this.was[i] + (this.pos[i] - this.was[i]) * frac); }
  get moving() { return this.vel[0] !== 0 || this.vel[1] !== 0; }

  // ---- errands
  /** Cost of going from a to b, null if it would not do that. */
  likes(world, b, d) {
    const p = world.places.get(b);
    if (!p || p.tags.has("station") || world.boxes.has(b)) return null;
    if (this.kind === "walker") return p.tags.has("walkway") || p.tags.has("crossing") ? 1 : 3;
    if (!p.dirs.size || p.tags.has("single_lane")) return null;
    const along = p.dirs.has(d), against = p.dirs.has(back(d));
    return 1 + (against && !along ? 9 : 0) + (!along && !against && !p.tags.has("junction") ? 3 : 0);
  }

  route(world, goal, avoid = new Set()) {
    const best = new Map([[this.cell, 0]]), prev = new Map(), heap = new Heap((p, q) => p[0] - q[0]);
    heap.push([0, this.cell]);
    while (heap.size) {
      const [cost, a] = heap.pop();
      if (a === goal) {
        const path = [];
        for (let c = a; prev.has(c); c = prev.get(c)) path.unshift(c);
        return path;
      }
      for (let d = 0; d < 4; d++) {
        const b = world.next(a, d), like = avoid.has(b) ? null : this.likes(world, b, d);
        if (like !== null && cost + like < (best.get(b) ?? Infinity)) {
          best.set(b, cost + like);
          prev.set(b, a);
          heap.push([cost + like, b]);
        }
      }
    }
    return [];
  }

  errand(world, robot, avoid) {
    if (this.beat) {
      const [x, y] = this.beat.near;
      if (avoid || Math.hypot(robot[0] - x, robot[1] - y) > this.beat.within) return;
      this.path = this.beat.path.slice(1);
      this.beat.path = [...this.beat.path].reverse();
      return;
    }
    const cells = keep => [...world.places].filter(([, p]) => keep(p)).map(([c]) => c);
    let goals;
    if (this.kind === "walker") {
      const walk = cells(p => p.tags.has("walkway")), pick = cells(p => p.dirs.size && !p.tags.has("main") && !p.tags.has("crossing"));
      goals = pick.length && this.dice.random() < 0.45 || !walk.length ? pick : walk;
    } else goals = cells(p => p.dirs.size && !["single_lane", "junction", "crossing"].some(t => p.tags.has(t)));
    this.path = this.route(world, this.dice.choice(goals), avoid);
  }

  // ---- moving
  /** Somebody closer than `gap` in the direction I am heading? */
  inTheWay(world, others) {
    const [gx, gy] = world.xy(this.path[0]), tx = gx - this.pos[0], ty = gy - this.pos[1], n = Math.hypot(tx, ty) || 1;
    return others.some(([ox, oy]) => {
      const dx = ox - this.pos[0], dy = oy - this.pos[1], along = (dx * tx + dy * ty) / n;
      return along > 0 && along < this.gap && Math.abs(dx * ty - dy * tx) / n < this.side;
    });
  }

  /** One tick. `robots`: where the robot is and where it will be. */
  step(world, robots, movers, seconds) {
    this.was = this.pos;
    this.vel = [0, 0];
    this.still++;
    if (this.held) return;
    if (this.dwell > 0) { this.dwell--; return; }
    if (this.path.slice(0, 3).some(c => world.boxes.has(c))) this.path = this.beat ? [] : this.route(world, this.path.at(-1));
    if (!this.path.length) {
      this.errand(world, robots[0]);
      if (!this.path.length) return;
    }
    // people step around each other, drivers wait for people, everybody minds the robot
    const watch = robots.concat(movers.filter(m => m !== this && (this.kind === "forklift" || m.kind === "forklift")).map(m => m.pos));
    if (this.inTheWay(world, watch)) {
      if (++this.blocked > 4) {
        const avoid = new Set(watch.flatMap(([x, y]) => world.at([x, y]) < 0 ? [] : world.around(world.at([x, y]), 1)
          .filter(c => Math.hypot(world.xy(c)[0] - x, world.xy(c)[1] - y) < 1)));
        avoid.delete(this.cell);
        this.errand(world, robots[0], avoid);
        this.blocked = 0;
      }
      return;
    }
    this.blocked = 0;
    let far = this.speed * seconds;
    while (far > 1e-9 && this.path.length && !this.inTheWay(world, watch)) {
      const [gx, gy] = world.xy(this.path[0]), tx = gx - this.pos[0], ty = gy - this.pos[1], n = Math.hypot(tx, ty), go = Math.min(far, n, 0.15);
      if (n) this.pos = [this.pos[0] + tx / n * go, this.pos[1] + ty / n * go];
      far -= go;
      if (go >= n - 1e-9) this.cell = this.path.shift();
    }
    this.vel = [(this.pos[0] - this.was[0]) / seconds, (this.pos[1] - this.was[1]) / seconds];
    if (this.moving) this.facing = this.vel;
    this.still = 0;
    if (!this.path.length) this.dwell = this.beat ? 6 : world.has(this.cell, "walkway") ? this.dice.int(0, 6) : this.dice.int(8, 26);
  }
}

/** Where the people a robot can see will be, tick by tick, as sets of floor cells. */
class Outlook {
  constructor(world, seen, now, tick) {
    Object.assign(this, { now, taken: [], close: [], crossing: new Map() });
    for (let k = 0; k < PREDICT + 2; k++) {
      const taken = new Set(), close = new Set();
      for (const m of seen) {
        const moving = m.vel[0] !== 0 || m.vel[1] !== 0;
        if (moving && k > PREDICT) continue;
        const x = m.pos[0] + m.vel[0] * tick * k, y = m.pos[1] + m.vel[1] * tick * k;
        for (let cx = Math.floor(x - 2); cx <= Math.ceil(x + 2); cx++) for (let cy = Math.floor(y - 2); cy <= Math.ceil(y + 2); cy++) {
          const gap = Math.hypot(Math.max(Math.abs(cx - x) - 0.5, 0), Math.max(Math.abs(cy - y) - 0.5, 0)), cell = world.id(cx, cy);
          if (cell < 0) continue;
          if (gap < m.body + MARGIN) taken.add(cell);
          if (gap < CLOSE - 0.5) close.add(cell);
        }
        const here = world.places.get(world.at([x, y]));
        if (moving && here && here.crossing !== null) this.crossing.set(here.crossing, now + k + 1);
      }
      this.taken.push(taken);
      this.close.push(close);
    }
  }

  any(sets, cells, t0, t1) {
    for (let k = t0; k <= t1; k++) {
      const set = sets[Math.min(Math.max(k - this.now, 0), sets.length - 1)];
      for (let i = 1; i < cells.length; i++) if (set.has(cells[i])) return true;
    }
    return false;
  }
  inTheWay(s) { return this.any(this.taken, s.cells, s.t0 - 1, s.t1 + 1); }
  near(s) { return this.any(this.close, s.cells, s.t0, s.t1); }
}
