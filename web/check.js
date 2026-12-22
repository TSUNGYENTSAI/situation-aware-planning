// Drives the cases in expected.js with the JavaScript planner and compares every tick with what Python did.
"use strict";

function replay(sim, others) {
  sim.events = function () {
    const { boxes, people } = others[this.now];
    this.world.boxes = new Set(boxes.map(([x, y]) => this.world.id(x, y)));
    this.movers = people.map(([kind, cx, cy, x, y, vx, vy, still]) => ({
      kind, cell: this.world.id(cx, cy), vel: [vx, vy], body: KINDS[kind].body, still, during: () => [x, y] }));
  };
  sim.movePeople = () => {};
}

/** Returns the number of ticks compared and, if any, the first difference. */
function checkCase({ scene, rules, ticks, others }) {
  const sim = new Simulation({ ...scene, walkers: 0, forklifts: 0, litter: null }, new Rulebook(DATA.rulebook, rules));
  if (others) replay(sim, others);
  const cells = new Set();
  let cost = 0;
  for (const [i, expected] of ticks.entries()) {
    const begin = Date.now(), { robot: r, world } = sim;
    sim.think();
    cost += Date.now() - begin;
    const why = r.goal === null || r.cell === r.goal ? [] : sim.pausedBy.length ? sim.pausedBy : sim.planned ? sim.suspects().filter(rule => sim.without(rule)).map(rule => rule.id) : [];
    const got = [...world.xy(r.cell), HEADINGS[r.heading], Math.max(r.commit, i), Math.max(r.end, i), r.plan ? r.plan.expanded : 0,
      r.steps.map(s => [...world.xy(s.b), s.t1]), why.sort()];
    cells.add(r.cell);
    if (JSON.stringify(got) !== JSON.stringify(expected)) return { compared: i, tick: i, expected, got };
    sim.advance();
  }
  return { compared: ticks.length, cells: cells.size, done: sim.robot.done, ms: cost / ticks.length };
}

/** Drives the shared warehouse with random people. How often does the moving robot touch somebody, and how close does it get? */
function audit(seed, seconds) {
  const { scene } = DATA.situations[0], sim = new Simulation(scene, new Rulebook(DATA.rulebook), { seed }), ROBOT = 0.33, PARTS = 10;
  let contacts = 0, closest = Infinity, touching = false;
  for (let i = 0; i < seconds / TICK; i++) {
    sim.think();
    for (let k = 0; k < PARTS; k++) {
      const [x, y] = pose(sim.world, sim.robot, i + k / PARTS), [x2, y2] = pose(sim.world, sim.robot, i + (k + 1) / PARTS);
      if (Math.hypot(x2 - x, y2 - y) < 1e-6) continue;          // standing still is the safe state
      const gap = Math.min(...sim.movers.map(m => { const [mx, my] = m.during(k / PARTS); return Math.hypot(mx - x, my - y) - ROBOT - m.body; }));
      closest = Math.min(closest, gap);
      if (gap < 0 && !touching) contacts++;
      touching = gap < 0;
    }
    sim.advance();
  }
  return { contacts, closest, errands: sim.robot.done };
}
