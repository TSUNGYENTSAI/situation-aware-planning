// The rulebook as constraints on single steps. A port of saplan/facts.py and saplan/rules.py.
// Facts say what is the case. The rulebook says what follows. Nothing here knows a manoeuvre.
"use strict";

/** Facts that depend on the map only: (world, robot, step) -> how strongly it holds. */
const MAP_FACTS = {
  off_road: (w, me, s) => s.cells.some(c => !w.places.has(c)),
  thing_there: (w, me, s) => me.things.size > 0 && s.cells.some((c, i) => i && me.things.has(c)),
  someone_elses_station: (w, me, s) => s.cells.some((c, i) => i && c !== me.goal && w.has(c, "station")),
  in_speed_zone: (w, me, s) => s.cells.reduce((low, c) => {
    const v = w.places.get(c).speed;
    return v && (!low || v < low) ? v : low;
  }, 0),
  on_walkway: (w, me, s) => s.a !== s.b && s.cells.some((c, i) => i && w.has(c, "walkway")),
  at_blind_corner: (w, me, s) => w.has(s.b, "blind"),
  onto_a_crossing: (w, me, s) => w.has(s.b, "crossing") && !w.has(s.a, "crossing"),
  against_lane: (w, me, s) => {
    const dirs = w.places.get(s.b).dirs;
    return s.a !== s.b && dirs.has(back(s.heading)) && !dirs.has(s.heading);
  },
  across_lane: (w, me, s) => {
    const dirs = w.places.get(s.b).dirs;
    return s.a !== s.b && dirs.size > 0 && (s.cells.length > 2 || !(dirs.has(s.heading) || dirs.has(back(s.heading))));
  },
  turns: (w, me, s) => s.turned,
  ticks: (w, me, s) => s.t1 - s.t0,
};

// What depends on nothing but the building is worked out once per step and then kept with the step.
for (const name of ["off_road", "in_speed_zone", "on_walkway", "at_blind_corner", "onto_a_crossing", "against_lane", "across_lane"]) {
  const fact = MAP_FACTS[name];
  MAP_FACTS[name] = (w, me, s) => s.map[name] ??= fact(w, me, s);
}

/** Facts that depend on who is where when. There is one robot here, so the facts about other robots are left out. */
const MOVING_FACTS = {
  person_there: (w, me, s) => me.outlook.inTheWay(s),
  person_close: (w, me, s) => me.outlook.near(s),
  crossing_in_use: (w, me, s) => s.cells.some((c, i) => i && s.t0 < (me.outlook.crossing.get(w.places.get(c).crossing) || 0)),
};

/** Facts about standing somewhere, with a heading. */
const PLACE_FACTS = {
  in_junction: (w, cell) => w.has(cell, "junction"),
  in_single_lane: (w, cell) => w.has(cell, "single_lane"),
  in_crossing: (w, cell) => w.has(cell, "crossing") || w.has(cell, "walkway"),
  facing_traffic: (w, cell, h) => { const { dirs } = w.places.get(cell); return dirs.size > 0 && !dirs.has(h); },
};

// Costs are lists, one number per level, compared from the first level on.
function plus(a, b) {
  const sum = a.slice();
  for (let i = 0; i < sum.length; i++) sum[i] += b[i];
  return sum;
}
function compare(a, b) {
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] - b[i];
  return 0;
}

class Rulebook {
  /** `overrides` patches the file by dotted path, e.g. {"travel_direction.forbid": true}. */
  constructor(data, overrides = {}) {
    this.data = JSON.parse(JSON.stringify(data));
    this.rules = new Map(this.data.rules.map(r => [r.id, r]));
    for (const [path, value] of Object.entries(overrides || {})) {
      const keys = path.split("."), last = keys.pop();
      let node = this.rules.has(keys[0]) ? this.rules.get(keys.shift()) : this.data;
      for (const key of keys) node = node[key];
      node[last] = value;
    }
    this.zero = this.data.levels.map(() => 0);
    this.level = Object.fromEntries(this.data.levels.map((name, i) => [name, i]));
  }

  /** The rules of one kind. `off` is the switch in the playground: as if the line were not in the file. */
  select(kind, table, without = []) {
    return [...this.rules.values()].filter(r => kind in r && r.where in table && !r.off && !without.includes(r.id))
      .map(r => [r, table[r.where]]);
  }
}

/** The rulebook bound to one robot at one moment. This is all the search ever sees. */
class Constraints {
  constructor(book, world, me, without = []) {
    Object.assign(this, { book, world, me });
    this.stops = book.select("no_stop", PLACE_FACTS, without);
    for (const kind of ["forbid", "limit", "cost"]) {
      this[kind] = book.select(kind, MAP_FACTS, without);
      this[kind + "Now"] = book.select(kind, MOVING_FACTS, without);
    }
  }

  fixed(step) { return !this.forbid.some(([, fact]) => fact(this.world, this.me, step)); }
  free(step) { return !this.forbidNow.some(([, fact]) => fact(this.world, this.me, step)); }
  speed(step) { return this.slowest(this.limit, step, this.book.data.speed); }
  speedNow(step, limit) { return this.slowest(this.limitNow, step, limit); }
  /** The same, given who will still be standing around when everybody who is moving has gone. */
  speedLater(step) {
    const late = this.me.outlook.now + PREDICT + 1;
    return this.speedNow({ ...step, t0: late, t1: late }, this.speed(step));
  }
  price(step) { return this.sum(this.cost, step); }
  priceNow(step) { return this.sum(this.costNow, step); }
  mayStop(cell, heading) { return !this.stops.some(([, fact]) => fact(this.world, cell, heading)); }

  /** What it costs to be slower than the map alone would allow. */
  delay(ticks) {
    const time = this.book.rules.get("time");
    return this.book.data.levels.map(level => level === time.level ? ticks * time.cost : 0);
  }

  slowest(rules, step, limit) {
    for (const [rule, fact] of rules) {
      const found = fact(this.world, this.me, step);
      if (found) limit = Math.min(limit, rule.limit === "zone" ? found : rule.limit);
    }
    return limit;
  }

  sum(rules, step) {
    const total = this.book.zero.slice();
    for (const [rule, fact] of rules) total[this.book.level[rule.level]] += rule.cost * fact(this.world, this.me, step);
    return total;
  }

  /** Which rules a cost-to-go depends on. Decides whether a computed one can be used again. */
  mapRules() { return [...this.forbid, ...this.limit, ...this.cost, ...this.limitNow].map(([rule]) => rule.id).join(); }
}
