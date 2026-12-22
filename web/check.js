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
