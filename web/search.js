// Search over (cell, heading, time). A port of saplan/search.py.
// It only asks the constraints whether a step is allowed, what it costs and where stopping is allowed.
"use strict";

const TICK = 0.5;       // [s]
const RESERVE = 0.85;   // plan with this share of the speed limit

/** A queue that always gives the smallest item first. */
class Heap {
  constructor(order) { this.order = order; this.items = []; }
  get size() { return this.items.length; }
  push(item) {
    const a = this.items;
    let i = a.length;
    for (let up; i > 0 && this.order(item, a[up = (i - 1) >> 1]) < 0; i = up) a[i] = a[up];
    a[i] = item;
  }
  pop() {
    const a = this.items, top = a[0], item = a.pop();
    if (a.length) {
      let i = 0;
      for (let child; (child = 2 * i + 1) < a.length; i = child) {
        if (child + 1 < a.length && this.order(a[child + 1], a[child]) < 0) child++;
        if (this.order(item, a[child]) <= 0) break;
        a[i] = a[child];
      }
      a[i] = item;
    }
    return top;
  }
}

/** Everything the robot could do next, as steps from a to b. The same for ever, so kept with the world. */
function candidateMoves(w, a, h) {
  const step = (b, heading, cells, turned, metres) =>
    ({ a, b, heading, t0: 0, t1: 1, cells, turned, metres, solid: true, limit: 0, pauses: [], map: {} });
  const turn = (d, turned) => step(w.next(a, d), d, [a, w.next(a, d)], turned, 1);
  const slide = side => {                                    // into the neighbouring lane while driving
    const ahead = w.next(a, h), b = w.next(ahead, side);
    return step(b, h, [a, ahead, w.next(a, side), b], 0, Math.SQRT2);
  };
  return w.moves[a * 4 + h] ||= [step(a, h, [a], 0, 0), turn(h, 0), turn(left(h), 1), turn(right(h), 1), turn(back(h), 2),
    slide(left(h)), slide(right(h))];
}

const duration = (metres, limit, turned) => metres ? turned + Math.ceil(metres / (RESERVE * limit) / TICK - 0.2) : 1;

/**
 * Map-only part of every step (allowed? how fast? price?), computed once per goal and known map. Only next to a thing,
 * a station or somebody who stands still does that depend on this robot and this moment; everywhere else it is worked out
 * once per set of rules.
 */
function movesUnder(con) {
  const { world, me } = con, common = world.common[con.mapRules()] ||= [], own = [];
  const special = new Set([...me.things, ...me.outlook.close.at(-1), ...Object.values(world.stations)].flatMap(c => world.around(c, 1)));
  const work = (a, h) => candidateMoves(world, a, h).filter(s => con.fixed(s)).map(candidate => {
    const limit = con.speedLater(candidate), s = { ...candidate, limit, t1: duration(candidate.metres, limit, candidate.turned) };
    return { s, price: con.price(s) };
  });
  return (a, h) => (special.has(a) ? own : common)[a * 4 + h] ||= work(a, h);
}

/** What is still ahead of every (cell, heading), under the same prices. Judges plans beyond their end. */
function costToGo(con, goal) {
  const moves = movesUnder(con), into = [], best = [], zero = con.book.zero;
  for (const cell of con.world.places.keys()) for (let h = 0; h < 4; h++) for (const { s, price } of moves(cell, h)) {
    if (s.a !== s.b) (into[s.b * 4 + s.heading] ||= []).push([cell * 4 + h, price]);
  }
  const heap = new Heap((p, q) => compare(p[0], q[0]));
  for (let h = 0; h < 4; h++) heap.push([best[goal * 4 + h] = zero, goal * 4 + h]);
  while (heap.size) {
    const [cost, node] = heap.pop();
    if (compare(cost, best[node]) > 0) continue;
    for (const [prev, price] of into[node] || []) {
      const n = plus(cost, price);
      if (!best[prev] || compare(n, best[prev]) < 0) heap.push([best[prev] = n, prev]);
    }
  }
  return { togo: best, moves };
}

function search(con, start, heading, tStart, now, goal, togo, moves, maxNodes = 30000) {
  const book = con.book.data, ticks = seconds => now + pyRound(seconds / TICK);
  const commitAt = ticks(book.commit), lookMin = ticks(book.horizon.min), lookMax = ticks(book.horizon.max);
  if (!togo[start * 4 + heading]) return null;
  const key = (cell, h, t, solid) => ((cell * 4 + h) * 2 + (solid ? 1 : 0)) * 4096 + (t - now);
  const root = { cell: start, h: heading, t: tStart, solid: true };
  root.key = key(start, heading, tStart, true);
  const best = new Map([[root.key, con.book.zero]]), parent = new Map(), commitOf = new Map();
  const heap = new Heap((p, q) => compare(p.f, q.f) || q.node.t - p.node.t || p.n - q.n);    // same cost: furthest in time first
  let pushed = 0, expanded = 0;
  heap.push({ f: togo[start * 4 + heading], n: pushed++, node: root });
  while (heap.size) {
    const { f, node } = heap.pop(), { cell, h, t } = node, g = best.get(node.key);
    if (compare(f, plus(g, togo[cell * 4 + h])) > 0) continue;
    if (++expanded > maxNodes) return null;
    let solid = node.solid;
    const standing = con.mayStop(cell, h);
    if (solid && (t >= commitAt || cell === goal) && standing) {
      solid = false;                                          // from here on the plan is a forecast
      commitOf.set(node.key, t);
    }
    if (cell === goal && standing || !solid && t >= lookMin && standing || t >= lookMax) return unroll(node, parent, commitOf, g, expanded);
    for (const { s: s0, price } of moves(cell, h)) {
      const s = { ...s0, t0: t, t1: t + s0.t1, solid }, ahead = togo[s.b * 4 + s.heading];
      if (s.metres) {
        s.limit = con.speedNow(s, s0.limit);
        s.t1 = t + duration(s.metres, s.limit, s.turned);
      }
      if (!ahead || !con.free(s)) continue;
      const n = plus(plus(plus(g, price), con.priceNow(s)), con.delay(s.t1 - t - s0.t1)), k = key(s.b, s.heading, s.t1, solid);
      if (!best.has(k) || compare(n, best.get(k)) < 0) {
        best.set(k, n);
        parent.set(k, { from: node, s });
        heap.push({ f: plus(n, ahead), n: pushed++, node: { cell: s.b, h: s.heading, t: s.t1, solid, key: k } });
      }
    }
  }
  return null;
}

/** Walk back from the end. The reserved part ends at the first place where the search called it a forecast. */
function unroll(node, parent, commitOf, cost, expanded) {
  const steps = [], end = node.t;
  let commit = end;
  for (let k = node.key; ; ) {
    if (commitOf.has(k)) commit = commitOf.get(k);
    if (!parent.has(k)) break;
    const { from, s } = parent.get(k);
    steps.unshift(s);
    k = from.key;
  }
  return { steps, commit, end, cost, expanded };
}
