// What the floor means. A port of saplan/world.py; see there for the reasoning.
// A cell is one number (y * width + x), a heading is 0..3.
"use strict";

const DIRS = [[1, 0], [0, 1], [-1, 0], [0, -1]], HEADINGS = "ENWS";
const left = h => (h + 1) % 4, right = h => (h + 3) % 4, back = h => (h + 2) % 4;

/** Python rounds halves to the even number. So do we, or some corners would be seen differently. */
function pyRound(x) {
  const r = Math.round(x);
  return Math.abs(x % 1) === 0.5 && r % 2 ? r - 1 : r;
}

class World {
  constructor(scene) {
    this.name = scene.name;
    [this.w, this.h] = scene.size;
    this.traffic = scene.traffic || "right";
    this.places = new Map();                   // cell -> {dirs, tags, speed, crossing}; no entry: a rack or a wall
    this.zones = scene.zones || [];
    this.stations = Object.fromEntries(Object.entries(scene.stations || {}).map(([k, [x, y]]) => [k, this.id(x, y)]));
    this.boxes = new Set();                    // what is really there; the robot only knows what it has seen
    this.seenFrom = new Map();
    this.moves = [];                           // see candidateMoves and movesUnder
    this.common = {};
    const axes = new Map(), walk = new Set();
    for (const road of scene.roads) {
      for (const cell of this.walkway(road)) walk.add(cell);
      for (const [cell, dirs] of this.lanes(road)) {
        const p = this.place(cell);
        dirs.forEach(d => p.dirs.add(d));
        axes.set(cell, (axes.get(cell) || new Set()).add(road.axis));
        if (road.main) p.tags.add("main");
        if (dirs.length === 2) p.tags.add("single_lane");
      }
    }
    for (const [cell, ax] of axes) {
      if (ax.size === 2) this.retag(this.places.get(cell), ["single_lane"], "junction");
    }
    for (const cell of walk) {
      const p = this.place(cell);
      if (p.dirs.size) this.retag(p, ["junction", "single_lane"], "crossing");
      else p.tags = new Set(["walkway"]);
    }
    this.numberCrossings();
    for (const zone of this.zones) {
      const [x0, y0, x1, y1] = zone.rect;
      for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) {
        const p = this.places.get(this.id(x, y));
        if (p) { p.tags.add(zone.kind).add(zone.id); p.speed = zone.speed || p.speed; }
      }
    }
    for (const cell of Object.values(this.stations)) this.places.set(cell, { dirs: new Set(), tags: new Set(["station"]), speed: 0, crossing: null });
    for (const [cell, p] of this.places) {
      if (p.dirs.size && this.around(cell, 2).some(q => !this.has(q, "station") && !this.sees(cell, q))) p.tags.add("blind");
    }
  }

  id(x, y) { return x < 0 || y < 0 || x >= this.w || y >= this.h ? -1 : y * this.w + x; }
  xy(cell) { return [cell % this.w, Math.floor(cell / this.w)]; }
  at(pos) { return this.id(pyRound(pos[0]), pyRound(pos[1])); }
  next(cell, dir) {
    if (cell < 0) return -1;
    const [x, y] = this.xy(cell);
    return this.id(x + DIRS[dir][0], y + DIRS[dir][1]);
  }
  has(cell, tag) { const p = this.places.get(cell); return p !== undefined && p.tags.has(tag); }

  place(cell) {
    if (!this.places.has(cell)) this.places.set(cell, { dirs: new Set(), tags: new Set(), speed: 0, crossing: null });
    return this.places.get(cell);
  }
  retag(p, gone, tag) { gone.forEach(t => p.tags.delete(t)); p.tags.add(tag); }

  /** [cell, allowed headings] of a road. Which lane runs which way follows from the traffic side. */
  lanes(road) {
    const [lo, hi] = road.span, along = road.axis === "x", out = [];
    let [first, second] = along ? [0, 2] : [3, 1];
    if (this.traffic === "left") [first, second] = [second, first];
    const rows = (road.lanes || 2) === 2 ? [[road.at, [first]], [road.at + 1, [second]]]
      : [[road.at, road.one_way ? [HEADINGS.indexOf(road.one_way)] : [first, second]]];
    for (let i = lo; i <= hi; i++) for (const [j, dirs] of rows) out.push([along ? this.id(i, j) : this.id(j, i), dirs]);
    return out;
  }

  /** The strip next to the lanes that belongs to people. */
  walkway(road) {
    const out = [];
    if (road.walkway) {
      const j = road.at + (road.walkway > 0 ? road.lanes || 2 : -1);
      for (let i = road.span[0]; i <= road.span[1]; i++) out.push(road.axis === "x" ? this.id(i, j) : this.id(j, i));
    }
    return out;
  }

  numberCrossings() {
    const todo = new Set([...this.places.keys()].filter(c => this.has(c, "crossing")));
    for (let number = 0; todo.size; number++) {
      const group = [todo.values().next().value];
      todo.delete(group[0]);
      for (const cell of group) {
        this.places.get(cell).crossing = number;
        for (let d = 0; d < 4; d++) if (todo.delete(this.next(cell, d))) group.push(this.next(cell, d));
      }
    }
  }

  /** Floor cells in the square around a cell. */
  around(cell, r) {
    const [x, y] = this.xy(cell), out = [];
    for (let dx = -r; dx <= r; dx++) for (let dy = -r; dy <= r; dy++) {
      const q = this.id(x + dx, y + dy);
      if (this.places.has(q)) out.push(q);
    }
    return out;
  }

  /** Is the straight line from a to b free of racks? A line that only touches a corner is free. */
  sees(a, b) {
    const [ax, ay] = this.xy(a), [bx, by] = this.xy(b), dx = bx - ax, dy = by - ay, n = 4 * Math.max(Math.abs(dx), Math.abs(dy), 1);
    return [1e-6, -1e-6].some(side => {
      for (let i = 0; i <= n; i++) {
        const x = Math.floor(ax + dx * i / n + 0.5 - side * dy), y = Math.floor(ay + dy * i / n + 0.5 + side * dx);
        if (!this.places.has(this.id(x, y))) return false;
      }
      return true;
    });
  }

  /** All floor cells visible from a cell. */
  view(cell, reach) {
    const key = cell + "/" + reach;
    if (!this.seenFrom.has(key)) {
      const [x, y] = this.xy(cell);
      this.seenFrom.set(key, new Set(this.around(cell, Math.floor(reach)).filter(q => {
        const [qx, qy] = this.xy(q);
        return (qx - x) ** 2 + (qy - y) ** 2 <= reach ** 2 && this.sees(cell, q);
      })));
    }
    return this.seenFrom.get(key);
  }
}
