// One robot in a warehouse it shares with people. A port of saplan/sim.py for a single robot.
// Twice a second it looks, updates what it knows and plans again. `replan` does the same in between, when the
// visitor has just changed something; the step the robot is in the middle of is always finished (or paused).
"use strict";

const SILENT = ["off_road", "someone_elses_station", "ticks", "turns", "across_lane"];    // always there, never news
const STAY = 24;        // ticks somebody stays where the visitor has put them
const ANGLE = DIRS.map(([x, y]) => Math.atan2(y, x));

/** Where the robot is at (fractional) tick t, following its steps literally. */
function pose(world, r, t) {
  for (const s of r.steps) if (s.t0 <= t && t <= s.t1) {
    const paused = s.pauses.reduce((sum, p) => sum + Math.min(1, Math.max(0, t - p)), 0);
    const go = Math.min(1, Math.max(0, (t - s.t0 - s.turned - paused) / Math.max(1e-9, s.t1 - s.t0 - s.turned - s.pauses.length)));
    const [ax, ay] = world.xy(s.a), [bx, by] = world.xy(s.b);
    return [ax + go * (bx - ax), ay + go * (by - ay)];
  }
  const last = r.steps.at(-1);
  return world.xy(last && t > last.t1 ? last.b : r.cell);
}

class Simulation {
  /** `loop` and `people` are what the playground adds to a scene; see situations.yaml. */
  constructor(scene, book, { seed = 1, loop = [], people = [] } = {}) {
    this.scene = scene;
    this.world = new World(scene);
    this.book = book || new Rulebook(DATA.rulebook, scene.rules);
    this.jobs = new Dice(seed);                    // independent dice, so that what the robot does
    this.dice = new Dice(seed + 1000);             // never changes what is thrown at it
    const r = scene.robots[0], station = at => typeof at === "string" ? this.world.stations[at] : this.world.id(...at);
    this.robot = {
      cell: station(r.at), heading: HEADINGS.indexOf(r.heading || "E"), goals: (r.goals || []).map(station), loop: loop.map(station), roam: r.roam, goal: null,
      steps: [], commit: 0, end: 0, waited: 0, busy: 0, done: 0, things: new Set(), outlook: null, plan: null,
    };
    this.lastSeen = new Map();                     // cell -> tick at which the thing there was last looked at
    this.script = (scene.boxes || []).map(b => ({ t: b.t || 0, cell: this.world.id(...b.at) }));
    this.expires = new Map();
    this.movers = [];
    this.now = this.clock = 0;                     // tick, and the same with its fraction
    this.maps = new Map();
    for (const [kind, letter] of [["walker", "P"], ["forklift", "F"]]) for (let i = 0; i < (scene[kind + "s"] || 0); i++) {
      const dice = new Dice(seed * 7919 + this.movers.length * 104729), home = this.world.xy(this.robot.cell);
      const spots = [...this.world.places].filter(([c, p]) => (kind === "walker" ? p.tags.has("walkway")
        : p.dirs.size && !["single_lane", "junction", "crossing"].some(t => p.tags.has(t)))
        && Math.hypot(this.world.xy(c)[0] - home[0], this.world.xy(c)[1] - home[1]) > 5).map(([c]) => c);
      this.movers.push(new Mover(this.world, letter + (i + 1), kind, dice.choice(spots), dice));
    }
    for (const { path, near, within, speed } of people) {
      const m = new Mover(this.world, "P" + (this.movers.length + 1), "walker", this.world.id(...path[0]), new Dice(seed));
      this.movers.push(Object.assign(m, { speed, beat: { path: path.map(c => this.world.id(...c)), near, within } }));
    }
  }

  // ---- the world changes, whether the robot sees it or not
  /** Is there room for something new? */
  clear(cell, room) {
    const [x, y] = this.world.xy(cell), r = this.robot, frac = this.clock - this.now;
    return [pose(this.world, r, this.clock), ...this.movers.map(m => m.during(frac))].every(([px, py]) => Math.hypot(px - x, py - y) >= room);
  }
  reserved(cell) { return this.robot.steps.some(s => s.t0 < this.robot.commit && s.cells.includes(cell)); }

  events() {
    const { world, now, scene: { litter } } = this;
    this.script = this.script.filter(({ t, cell }) => {
      if (t / TICK > now || !this.clear(cell, 1) || this.reserved(cell)) return true;
      world.boxes.add(cell);
      return false;
    });
    for (const [cell, t] of this.expires) if (t <= now) { world.boxes.delete(cell); this.expires.delete(cell); }
    if (litter && this.dice.random() < TICK / litter.every) {
      const cell = this.dice.choice([...world.places].filter(([, p]) => p.dirs.size && !p.tags.has("junction") && !p.tags.has("crossing")).map(([c]) => c));
      const last = this.dice.uniform(...litter.last);
      if (this.expires.size < litter.most && !world.boxes.has(cell) && this.clear(cell, 3) && !this.reserved(cell)) {
        world.boxes.add(cell);
        this.expires.set(cell, now + last / TICK);
      }
    }
  }

  /** People move at the end of a tick here, not at the start of the next, so that the view can draw them in between. */
  movePeople() {
    const robots = [1, 2].map(k => pose(this.world, this.robot, this.now + k));
    for (const m of this.movers) m.step(this.world, robots, this.movers, TICK);
  }

  // ---- what the robot notices
  look() {
    const { world, robot: r, now } = this, { sight, patience, memory } = this.book.data, view = world.view(r.cell, sight), frac = this.clock - now;
    const people = this.movers.map(m => ({ pos: m.during(frac), vel: m.vel, body: m.body, cell: m.cell, still: m.still }));
    r.outlook = new Outlook(world, people.filter(m => view.has(m.cell) || bodyCells(world, m.pos, m.body).some(c => view.has(c))), now, TICK);
    const there = new Set([...world.boxes, ...people.filter(m => m.still >= patience / TICK).map(m => world.at(m.pos))]);
    for (const c of view) if (there.has(c)) this.lastSeen.set(c, now);
    r.things = new Set([...world.places.keys()].filter(c => view.has(c) ? there.has(c)
      : r.things.has(c) && now - this.lastSeen.get(c) <= memory / TICK));       // not looked at for long: go and see
  }

  nextGoal() {
    const r = this.robot;
    if (r.goal !== null && r.cell !== r.goal || r.busy > this.now) return;
    if (r.goal !== null) { r.done++; r.goal = null; }
    if (!r.goals.length) r.goals = r.loop.filter(c => c !== r.cell);
    if (r.goals.length) {
      if (r.goals[0] !== r.cell) r.goal = r.goals.shift();
    } else if (r.roam) {
      const free = Object.entries(this.world.stations).filter(([n, c]) => r.roam.includes(n[0]) && c !== r.cell).map(([, c]) => c);
      if (free.length) r.goal = this.jobs.choice(free);
    }
  }

  // ---- the robot thinks
  /** The step it is in the middle of. */
  running() { return this.robot.steps.find(s => s.t0 < this.clock && this.clock < s.t1); }

  /** The default planner: the search, from the end of the running step on. */
  plan(without = []) {
    const { robot: r, book, world, now } = this, running = this.running(), con = new Constraints(book, world, r, without);
    const [cell, h, t] = running ? [running.b, running.heading, running.t1] : [r.cell, r.heading, now];
    const key = [r.goal, [...r.things].join(), [...r.outlook.close.at(-1)].join(), con.mapRules()].join("|");
    if (!this.maps.has(key)) {
      if (this.maps.size > 60) this.maps.clear();
      this.maps.set(key, costToGo(con, r.goal));
    }
    let { togo, moves } = this.maps.get(key);
    if (!togo[cell * 4 + h]) {                     // no way to the goal for now: nowhere is better than anywhere else,
      togo = [];                                   // so it ends up where it may wait
      for (const c of world.places.keys()) for (let k = 0; k < 4; k++) togo[c * 4 + k] = book.zero;
    }
    const plan = search(con, cell, h, t, now, r.goal, togo, moves);
    if (plan && running) plan.steps.unshift(running);
    return plan;
  }

  /** The rules that may be news. A rule matters right now if the plan would be different without it. */
  suspects() { return [...this.book.rules.values()].filter(r => !r.off && !SILENT.includes(r.where)); }
  without(rule) {
    const clock = this.clock;
    this.clock = this.plannedAt;                   // the same question at the same moment, with one rule less
    const other = this.plan([rule.id]), path = steps => steps.map(s => s.b + "@" + s.t1).join();
    this.clock = clock;
    return other && path(other.steps) !== path(this.robot.steps) ? other : null;
  }

  /** Is the step it is in the middle of no longer allowed? Then it stands still for a tick. */
  paused() {
    const r = this.robot, s = this.running(), con = new Constraints(this.book, this.world, r), rest = s && { ...s, t0: this.now };
    if (!s || s.a === s.b || con.free(rest)) return [];
    const last = s.pauses.length ? s.pauses.at(-1) + 1 : 0;
    if (this.clock === this.now || last <= this.clock) {
      r.steps = [{ ...s, t1: s.t1 + 1, pauses: [...s.pauses, Math.max(this.clock, last)] }];
      r.commit = r.end = s.t1 + 1;
    }
    return con.forbidNow.filter(([, fact]) => fact(this.world, r, rest)).map(([rule]) => rule.id);
  }

  /** No plan: finish what is reserved, as far as it is still allowed given what is known by now. */
  keepReserved() {
    const r = this.robot, con = new Constraints(this.book, this.world, r);
    const stop = r.steps.findIndex(s => s.t0 >= r.commit || s.t0 >= this.clock && !(con.fixed(s) && con.free(s)));
    if (stop >= 0) r.steps = r.steps.slice(0, stop);
    r.commit = r.end = r.steps.length ? r.steps.at(-1).t1 : this.now;
  }

  decide() {
    const r = this.robot;
    this.pausedBy = [];
    this.planned = false;
    if (r.goal === null || r.cell === r.goal && !this.running()) return;
    this.pausedBy = this.paused();
    const plan = this.pausedBy.length ? null : this.plan();
    this.planned = plan !== null;
    this.plannedAt = this.clock;
    if (plan) Object.assign(r, { steps: plan.steps, commit: plan.commit, end: plan.end, plan });
    else if (!this.pausedBy.length) this.keepReserved();
  }

  // ---- time
  /** Everything that happens at the start of a tick. */
  think() {
    this.clock = this.now;
    this.events();
    this.look();
    this.nextGoal();
    this.decide();
    this.movePeople();
  }

  /** The visitor changed something part of the way through a tick. */
  replan(frac = this.clock - this.now) {
    this.clock = this.now + Math.min(frac, 0.999);
    this.look();
    this.decide();
  }

  advance() {
    const r = this.robot, now = this.clock = ++this.now;
    let moved = false;
    while (r.steps.length && r.steps[0].t1 <= now) {
      const s = r.steps.shift();
      [r.cell, r.heading] = [s.b, s.heading];
      moved ||= s.a !== s.b;
      if (r.cell === r.goal && moved) r.busy = now + pyRound((this.scene.service ?? 3) / TICK);
    }
    const s = r.steps[0], moving = moved || s && s.a !== s.b && !s.pauses.some(p => Math.floor(p) === now - 1);
    r.waited = moving || r.cell === r.goal || r.goal === null ? 0 : r.waited + 1;
  }

  step() { this.think(); this.advance(); }

  // ---- what the visitor can do
  forget() { this.maps.clear(); this.world.common = {}; }      // the rules or the map changed: nothing computed before holds

  toggleBox(cell) {
    const { world } = this;
    if (world.boxes.delete(cell)) { this.expires.delete(cell); return "gone"; }
    const running = this.running();
    if (!world.places.has(cell) || world.has(cell, "station") || !this.clear(cell, 0.95) || running && running.cells.includes(cell)) return null;
    world.boxes.add(cell);
    return "box";
  }

  addPerson(cell) {
    if (!this.clear(cell, 0.9) || this.world.has(cell, "station") || this.world.boxes.has(cell)) return null;
    const m = new Mover(this.world, "P" + (this.movers.length + 1), "walker", cell, new Dice(this.now * 31 + cell));
    m.dwell = STAY;
    this.movers.push(m);
    return m;
  }
  removePerson(m) { this.movers = this.movers.filter(other => other !== m); }

  /** Somebody is being dragged to `pos`. Racks, boxes and the robot itself are out of bounds. */
  hold(m, pos) {
    const cell = this.world.at(pos), [x, y] = pose(this.world, this.robot, this.clock);
    if (!this.world.places.has(cell) || this.world.boxes.has(cell) || Math.hypot(pos[0] - x, pos[1] - y) < 0.75) return false;
    Object.assign(m, { held: true, pos, was: pos, cell, vel: [0, 0], path: [], beat: null, still: 0 });
    return true;
  }
  /** ... and let go. After a moment they carry on with errands of their own. */
  release(m) { Object.assign(m, { held: false, dwell: STAY, blocked: 0 }); }

  sendTo(cell) { Object.assign(this.robot, { goal: cell, busy: 0 }); }

  setTraffic(side) {
    const old = this.world;
    this.scene = { ...this.scene, traffic: side };
    this.world = new World(this.scene);
    this.world.boxes = old.boxes;
    this.world.seenFrom = old.seenFrom;
    for (const m of this.movers) if (!m.beat) m.path = [];
    this.forget();
  }
}
