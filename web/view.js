// Everything that is drawn. Colours are those of saplan/viz.py; the dark ones are derived from them.
"use strict";

const COLORS = {
  light: {
    ink: "#191919", soft: "#666666", faint: "#c9c9c4", paper: "#ffffff", grid: "#e8e8e4",
    floor: "#f1f0ec", main: "#e3e0d6", single_lane: "#d3e8dd", junction: "#d3d0c4", walkway: "#fbeec2",
    rack: "#a3a097", bay: "#b4b1a8", mark: "#ffffff", centre: "#b5b2a8", box: "#3b3a36",
    ego: "#257de0", ghost: "#f47230", person: "#ec4647", truck: "#8a5a00",
  },
  dark: {
    ink: "#f1f0ec", soft: "#a6a49c", faint: "#504e48", paper: "#1b1a18", grid: "#33322e",
    floor: "#45433d", main: "#4e4b43", single_lane: "#36574a", junction: "#5a574d", walkway: "#6b5a24",
    rack: "#24231f", bay: "#2d2b27", mark: "#8b887d", centre: "#77746a", box: "#f1f0ec",
    ego: "#58a6ff", ghost: "#ff8a4c", person: "#ff6a63", truck: "#e0a43a",
  },
};
const ease = (from, to, seconds, constant) => from + (to - from) * (1 - Math.exp(-seconds / constant));

class View {
  constructor(canvas) {
    this.canvas = canvas;
    this.g = canvas.getContext("2d");
    this.floor = document.createElement("canvas");
    this.camera = null;
    this.pings = [];                               // short-lived rings: noticed something, touched somebody
    this.hover = null;
  }

  /** A new situation: forget everything that was moving. */
  show(world) {
    this.world = world;
    this.lit = new Float32Array(world.w * world.h);     // how brightly each cell is drawn as seen
    this.known = new Map();                             // the same for boxes: noticed or not
    this.robot = null;
    this.camera = null;
    this.pings = [];
    this.floorKey = "";
  }

  resize() {
    const { clientWidth: w, clientHeight: h } = this.canvas, dpr = Math.min(window.devicePixelRatio || 1, 3);
    if (this.canvas.width !== Math.round(w * dpr) || this.canvas.height !== Math.round(h * dpr)) {
      this.canvas.width = Math.round(w * dpr);
      this.canvas.height = Math.round(h * dpr);
      this.camera = null;
    }
    this.dpr = dpr;
    this.wide = w;
    // whole pixels per metre, so that neighbouring cells meet exactly
    const fit = Math.min(w / (this.world.w + 0.3), h / (this.world.h + 0.3));
    this.follows = fit < 14;
    this.px = Math.max(1, Math.floor((this.follows ? Math.max(20, h / (this.world.h + 0.3)) : Math.min(fit, 80)) * dpr));
  }

  /** Metres to device pixels; y points up on the floor and down on the screen. */
  X(x) { return (x - this.camera[0]) * this.px + this.canvas.width / 2; }
  Y(y) { return (this.camera[1] - y) * this.px + this.canvas.height / 2; }
  /** Screen position to metres. */
  toFloor(clientX, clientY) {
    const box = this.canvas.getBoundingClientRect();
    return [((clientX - box.left) * this.dpr - this.canvas.width / 2) / this.px + this.camera[0],
      this.camera[1] - ((clientY - box.top) * this.dpr - this.canvas.height / 2) / this.px];
  }

  aim(seconds) {
    const { w, h } = this.world, half = [this.canvas.width, this.canvas.height].map(n => n / 2 / this.px);
    let aim = [(w - 1) / 2, (h - 1) / 2];
    if (this.follows && this.robot) aim = aim.map((middle, i) => {
      const size = [w, h][i];
      return size <= 2 * half[i] ? middle : Math.min(size - 0.5 - half[i], Math.max(half[i] - 0.5, this.robot.at[i]));
    });
    this.camera = this.camera && this.follows ? this.camera.map((c, i) => ease(c, aim[i], seconds, 0.35)) : aim;
  }

  ping(cell, color) { this.pings.push({ at: Array.isArray(cell) ? cell : this.world.xy(cell), color, age: 0 }); }

  // ---- the building: drawn once, then copied
  drawFloor() {
    const { world, px, colors: C, canvas } = this;
    const rim = this.rim = 1 + Math.ceil(Math.max(0, canvas.width / px - world.w, canvas.height / px - world.h) / 2);     // racks beyond the edge
    const key = [px, rim, this.theme, world.traffic].join();
    if (key === this.floorKey) return;
    this.floorKey = key;
    const W = world.w + 2 * rim, H = world.h + 2 * rim, f = this.floor, g = f.getContext("2d");
    f.width = W * px;
    f.height = H * px;
    const X = x => (x + rim) * px, Y = y => (world.h - 1 - y + rim) * px;       // left and upper edge of a cell
    g.fillStyle = C.rack;
    g.fillRect(0, 0, f.width, f.height);
    g.fillStyle = C.bay;
    for (let x = -rim; x < world.w + rim; x++) for (let y = -rim; y < world.h + rim; y++) {
      if (world.places.has(world.id(x, y))) continue;
      g.beginPath();
      g.roundRect(X(x) + 0.06 * px, Y(y) + 0.06 * px, 0.88 * px, 0.88 * px, 0.08 * px);
      g.fill();
    }
    for (const [cell, p] of world.places) {
      const [x, y] = world.xy(cell), kind = ["walkway", "junction", "single_lane", "main"].find(t => p.tags.has(t));
      g.fillStyle = p.tags.has("station") ? C.bay : C[kind || "floor"];
      g.fillRect(X(x), Y(y), px, px);
      if (p.tags.has("station")) {
        g.fillStyle = C.paper;
        g.beginPath();
        g.roundRect(X(x) + 0.1 * px, Y(y) + 0.1 * px, 0.8 * px, 0.8 * px, 0.1 * px);
        g.fill();
        g.fillStyle = C.soft;
        g.font = `600 ${0.36 * px}px Helvetica Neue, Arial, sans-serif`;
        g.textAlign = "center";
        g.textBaseline = "middle";
        g.fillText(Object.keys(world.stations).find(k => world.stations[k] === cell), X(x) + px / 2, Y(y) + 0.52 * px);
      }
    }
    g.lineCap = "round";
    for (const [cell, p] of world.places) {
      const [x, y] = world.xy(cell), cx = X(x) + px / 2, cy = Y(y) + px / 2;
      if (p.tags.has("crossing")) {                              // zebra, stripes along the road
        const alongX = ![...p.dirs].some(d => d % 2);
        g.fillStyle = C.mark;
        for (const k of [-0.375, -0.125, 0.125, 0.375]) {
          if (alongX) g.fillRect(X(x), cy + (k - 0.07) * px, px, 0.14 * px);
          else g.fillRect(cx + (k - 0.07) * px, Y(y), 0.14 * px, px);
        }
      }
      if (p.dirs.size !== 1 || p.tags.has("junction") || p.tags.has("crossing")) continue;
      const [d] = p.dirs, [dx, dy] = DIRS[d];
      if ((x + y) % 3 === 0) {                                    // travel direction
        const tip = [cx + 0.2 * dx * px, cy - 0.2 * dy * px], wing = 0.16 * px;
        g.strokeStyle = C.mark;
        g.lineWidth = 0.07 * px;
        g.beginPath();
        g.moveTo(tip[0] - wing * (dx + dy), tip[1] + wing * (dy + dx));
        g.lineTo(...tip);
        g.lineTo(tip[0] - wing * (dx - dy), tip[1] + wing * (dy - dx));
        g.stroke();
      }
      const q = world.places.get(world.next(cell, left(d)));      // line towards the opposite lane
      const other = world.places.get(world.next(cell, right(d)));
      for (const [n, side] of [[q, 1], [other, -1]]) {
        if (d > 1 || !n || !n.dirs.has(back(d)) || n.tags.has("junction") || n.tags.has("crossing")) continue;
        const ox = -dy * 0.5 * side, oy = dx * 0.5 * side;
        g.strokeStyle = C.centre;
        g.lineWidth = 0.045 * px;
        g.beginPath();
        g.moveTo(cx + (ox - 0.28 * dx) * px, cy - (oy - 0.28 * dy) * px);
        g.lineTo(cx + (ox + 0.28 * dx) * px, cy - (oy + 0.28 * dy) * px);
        g.stroke();
      }
    }
    for (const { rect: [x0, y0, x1, y1], label, id } of world.zones) {
      g.strokeStyle = C.soft;
      g.lineWidth = Math.max(1, 0.05 * px);
      g.setLineDash([0.12 * px, 0.16 * px]);
      g.strokeRect(X(x0), Y(y1), (x1 - x0 + 1) * px, (y1 - y0 + 1) * px);
      g.setLineDash([]);
      g.fillStyle = C.ink;
      g.font = `${0.44 * px}px Helvetica Neue, Arial, sans-serif`;
      g.textAlign = "left";
      g.textBaseline = "top";
      g.fillText(label || id, X(x0) + 0.15 * px, Y(y1) + 0.14 * px);
    }
  }

  // ---- one moment
  /** `seconds` have passed on the visitor's clock, `simulated` in the warehouse. */
  draw(sim, { seconds, simulated, theme, ghost, onlyKnown, tool }) {
    const { g, world, canvas } = this, r = sim.robot, t = sim.clock, C = this.colors = COLORS[theme];
    this.theme = theme;
    this.resize();
    this.moveRobot(sim, simulated);
    this.aim(seconds);
    this.drawFloor();
    const { px } = this, x0 = Math.round(this.X(-0.5 - this.rim)), y0 = Math.round(this.Y(world.h - 0.5 + this.rim));
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.fillStyle = C.rack;
    g.fillRect(0, 0, canvas.width, canvas.height);
    g.drawImage(this.floor, x0, y0);
    const ox = x0 + (this.rim + 0.5) * px, oy = y0 + (world.h - 0.5 + this.rim) * px;
    const X = this.sx = x => ox + x * px, Y = this.sy = y => oy - y * px;

    // what it can see right now
    const view = world.view(r.cell, sim.book.data.sight);
    g.fillStyle = C.ego;
    for (const cell of world.places.keys()) {
      const lit = this.lit[cell] = ease(this.lit[cell], view.has(cell) ? 1 : 0, seconds, 0.12);
      if (lit < 0.02) continue;
      const [x, y] = world.xy(cell);
      g.globalAlpha = lit * (theme === "dark" ? 0.2 : 0.14);
      g.fillRect(X(x) - px / 2, Y(y) - px / 2, px, px);
    }
    g.globalAlpha = 1;

    this.drawBoxes(sim, seconds, onlyKnown);
    const here = this.robot.at;
    if (ghost) this.trail(ghost.steps, t, here, Infinity, { color: C.ghost, width: 0.13, dash: [0.22, 0.2] });
    this.trail(r.steps, t, here, Infinity, { color: C.ego, width: 0.11, dash: [0.001, 0.26] });
    this.trail(r.steps, t, here, r.commit, { color: C.ego, width: 0.16 });
    if (ghost) this.endOf(ghost, C.ghost);
    this.endOf(r, C.ego);
    if (r.goal !== null) {
      const [x, y] = world.xy(r.goal);
      g.strokeStyle = C.ego;
      g.lineWidth = 0.1 * px;
      g.beginPath();
      g.roundRect(X(x) - 0.44 * px, Y(y) - 0.44 * px, 0.88 * px, 0.88 * px, 0.14 * px);
      g.stroke();
    }
    for (const m of sim.movers) this.drawPerson(m, m.during(t - sim.now), view, seconds, onlyKnown);
    this.drawRobot();
    this.drawPings(seconds);
    this.drawHover(sim, tool);
  }

  /** The planner thinks in cells and ticks. The picture follows it a tenth of a second behind, which rounds the corners. */
  moveRobot(sim, simulated) {
    const { world } = this, r = sim.robot, to = pose(world, r, sim.clock);
    const s = r.steps.find(s => s.t0 <= sim.clock && sim.clock <= s.t1);
    let angle = ANGLE[s ? s.heading : r.heading];
    if (s && s.cells.length > 2) {                                // sliding into the other lane
      const [ax, ay] = world.xy(s.a), [bx, by] = world.xy(s.b);
      angle += 0.7 * wrap(Math.atan2(by - ay, bx - ax) - angle);
    }
    if (!this.robot) { this.robot = { at: to, angle }; return; }
    this.robot.at = this.robot.at.map((v, i) => ease(v, to[i], simulated, 0.13));
    this.robot.angle += wrap(angle - this.robot.angle) * (1 - Math.exp(-simulated / 0.16));
  }

  /** The rest of a plan from where the robot is, with rounded corners. */
  trail(steps, t, from, until, { color, width, dash = [] }) {
    const { g, px, world } = this, points = [from];
    for (const s of steps) if (s.t1 > t && s.t0 < until && s.a !== s.b) points.push(world.xy(s.b));
    const p = points.map(([x, y]) => [this.sx(x), this.sy(y)]);
    g.strokeStyle = color;
    g.lineWidth = width * px;
    g.lineCap = g.lineJoin = "round";
    if (p.length > 1) {
      g.setLineDash(dash.map(d => d * px));
      g.beginPath();
      g.moveTo(...p[0]);
      for (let i = 1; i < p.length - 1; i++) g.arcTo(...p[i], ...p[i + 1], 0.42 * px);
      g.lineTo(...p.at(-1));
      g.stroke();
      g.setLineDash([]);
    }
  }

  /** Where the plan ends: a place where stopping is allowed, so it need not look any further. */
  endOf(r, color) {
    const last = r.steps.at(-1), { g, px } = this;
    if (!last || last.t1 < r.end || !r.steps.some(s => s.a !== s.b)) return;
    const [x, y] = this.world.xy(last.b);
    g.fillStyle = this.colors.paper;
    g.strokeStyle = color;
    g.lineWidth = 0.09 * px;
    g.beginPath();
    g.arc(this.sx(x), this.sy(y), 0.17 * px, 0, 7);
    g.fill();
    g.stroke();
  }

  drawBoxes(sim, seconds, onlyKnown) {
    const { g, px, world, colors: C } = this, known = sim.robot.things;
    for (const cell of this.known.keys()) if (!world.boxes.has(cell)) this.known.delete(cell);
    for (const cell of world.boxes) {
      const b = this.known.get(cell) || { solid: 0, size: 0 }, [x, y] = world.xy(cell);
      if (known.has(cell) && b.solid < 0.05 && this.known.has(cell)) this.ping(cell, C.ego);
      b.solid = ease(b.solid, known.has(cell) ? 1 : 0, seconds, 0.1);
      b.size = ease(b.size, 1, seconds, 0.06);
      this.known.set(cell, b);
      if (onlyKnown && b.solid < 0.05) continue;
      const half = 0.32 * px * b.size, cx = this.sx(x), cy = this.sy(y);
      g.lineWidth = Math.max(1, 0.055 * px);
      g.beginPath();
      g.roundRect(cx - half, cy - half, 2 * half, 2 * half, 0.07 * px);
      g.globalAlpha = b.solid;
      g.fillStyle = C.box;
      g.fill();
      g.globalAlpha = 1;
      g.strokeStyle = b.solid > 0.5 ? C.paper : C.box;
      g.stroke();
      g.beginPath();
      for (const s of [1, -1]) { g.moveTo(cx - 0.6 * half, cy - 0.6 * half * s); g.lineTo(cx + 0.6 * half, cy + 0.6 * half * s); }
      g.stroke();
    }
    const people = new Set(sim.movers.map(m => world.at(m.during(sim.clock - sim.now))));
    g.strokeStyle = C.ego;                                        // it remembers something that is gone
    g.lineWidth = Math.max(1, 0.06 * px);
    g.setLineDash([0.12 * px, 0.12 * px]);
    for (const cell of known) if (!world.boxes.has(cell) && !people.has(cell)) {
      const [x, y] = world.xy(cell);
      g.strokeRect(this.sx(x) - 0.32 * px, this.sy(y) - 0.32 * px, 0.64 * px, 0.64 * px);
    }
    g.setLineDash([]);
  }

  drawPerson(m, [x, y], view, seconds, onlyKnown) {
    const { g, px, colors: C } = this, seen = view.has(m.cell) || view.has(this.world.at([x, y]));
    m.shade = ease(m.shade ?? 1, seen ? 1 : onlyKnown ? 0 : 0.42, seconds, 0.12);
    if (m.shade < 0.03) return;
    const cx = this.sx(x), cy = this.sy(y), color = m.kind === "walker" ? C.person : C.truck;
    g.globalAlpha = m.shade;
    if (seen && m.moving && !m.held) {                            // where the robot expects them to go
      g.strokeStyle = color;
      g.lineWidth = 0.08 * px;
      g.lineCap = "round";
      g.setLineDash([0.001, 0.2 * px]);
      g.beginPath();
      g.moveTo(cx, cy);
      g.lineTo(cx + m.vel[0] * PREDICT * TICK * px, cy - m.vel[1] * PREDICT * TICK * px);
      g.stroke();
      g.setLineDash([]);
    }
    if (m.held || this.hover && this.hover.person === m) {
      g.fillStyle = color;
      g.globalAlpha = 0.22;
      g.beginPath();
      g.arc(cx, cy, 0.62 * px, 0, 7);
      g.fill();
      g.globalAlpha = 1;
    }
    g.fillStyle = color;
    g.strokeStyle = C.paper;
    g.lineWidth = Math.max(1, 0.05 * px);
    if (m.kind === "walker") {
      g.beginPath();
      g.arc(cx, cy, 0.28 * px, 0, 7);
      g.fill();
      g.stroke();
      g.fillStyle = C.paper;
      g.beginPath();
      g.arc(cx, cy, 0.11 * px, 0, 7);
      g.fill();
    } else {
      const aim = Math.atan2(m.facing[1], m.facing[0]);
      m.angle = m.angle === undefined ? aim : m.angle + wrap(aim - m.angle) * (1 - Math.exp(-seconds / 0.15));
      g.save();
      g.translate(cx, cy);
      g.rotate(-m.angle);
      g.strokeStyle = color;
      g.lineWidth = 0.08 * px;
      g.beginPath();
      for (const k of [-0.18, 0.18]) { g.moveTo(0.3 * px, k * px); g.lineTo(0.62 * px, k * px); }
      g.stroke();
      g.beginPath();
      g.roundRect(-0.45 * px, -0.32 * px, 0.75 * px, 0.64 * px, 0.08 * px);
      g.fill();
      g.strokeStyle = C.paper;
      g.lineWidth = Math.max(1, 0.05 * px);
      g.stroke();
      g.fillStyle = C.paper;
      g.fillRect(-0.02 * px, -0.2 * px, 0.12 * px, 0.4 * px);
      g.restore();
    }
    g.globalAlpha = 1;
  }

  drawRobot() {
    const { g, px, colors: C, robot: { at: [x, y], angle } } = this;
    g.save();
    g.translate(this.sx(x), this.sy(y));
    g.rotate(-angle);
    g.fillStyle = C.ego;
    g.globalAlpha = 0.24;
    g.beginPath();
    g.arc(0, 0, 0.56 * px, 0, 7);
    g.fill();
    g.globalAlpha = 1;
    g.strokeStyle = C.paper;
    g.lineWidth = Math.max(1, 0.06 * px);
    g.beginPath();
    g.arc(0, 0, 0.36 * px, 0, 7);
    g.fill();
    g.stroke();
    g.fillStyle = C.paper;                                        // where its front is
    g.beginPath();
    g.moveTo(0.23 * px, 0);
    g.lineTo(-0.1 * px, -0.17 * px);
    g.lineTo(-0.03 * px, 0);
    g.lineTo(-0.1 * px, 0.17 * px);
    g.fill();
    g.restore();
  }

  drawPings(seconds) {
    const { g, px } = this;
    this.pings = this.pings.filter(p => (p.age += seconds) < 0.7);
    for (const { at: [x, y], color, age } of this.pings) {
      g.globalAlpha = 1 - age / 0.7;
      g.strokeStyle = color;
      g.lineWidth = 0.09 * px;
      g.beginPath();
      g.arc(this.sx(x), this.sy(y), (0.4 + age * 1.3) * px, 0, 7);
      g.stroke();
    }
    g.globalAlpha = 1;
  }

  /** What a click would do here. */
  drawHover(sim, tool) {
    if (!this.hover || this.hover.person || !this.world.places.has(this.hover.cell)) return;
    const { g, px, colors: C, world } = this, { cell } = this.hover, [x, y] = world.xy(cell), cx = this.sx(x), cy = this.sy(y);
    g.globalAlpha = 0.55;
    g.lineWidth = Math.max(1, 0.06 * px);
    g.strokeStyle = tool === "person" ? C.person : world.has(cell, "station") ? C.ego : C.box;
    g.beginPath();
    if (tool === "person" && !world.has(cell, "station")) g.arc(cx, cy, 0.28 * px, 0, 7);
    else g.roundRect(cx - 0.4 * px, cy - 0.4 * px, 0.8 * px, 0.8 * px, 0.1 * px);
    g.stroke();
    g.globalAlpha = 1;
  }
}

const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));

/** How far ahead it looked, over the last minute. Dark: reserved. Light: forecast. */
function drawAhead(canvas, history, now, theme) {
  const C = COLORS[theme], dpr = Math.min(window.devicePixelRatio || 1, 3), w = canvas.clientWidth, h = canvas.clientHeight, g = canvas.getContext("2d");
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) [canvas.width, canvas.height] = [Math.round(w * dpr), Math.round(h * dpr)];
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const span = 60, end = Math.max(span, now), high = Math.max(10, ...history.map(p => p.total)) * 1.06, edge = 22, base = h - 4;
  const X = t => edge + (w - edge) * (t - end + span) / span, Y = v => base - (base - 6) * v / high;
  g.font = "11px Helvetica Neue, Arial, sans-serif";
  g.textBaseline = "middle";
  g.textAlign = "right";
  for (let v = 0; v < high; v += high > 22 ? 10 : 5) {
    g.fillStyle = C.grid;
    g.fillRect(edge, Math.round(Y(v)), w - edge, 1);
    g.fillStyle = C.soft;
    g.fillText(v, edge - 6, Y(v));
  }
  const area = value => {
    g.beginPath();
    for (const [i, p] of history.entries()) {
      const x0 = Math.max(edge, X(p.t)), x1 = Math.max(edge, X(i + 1 < history.length ? history[i + 1].t : now));
      if (x1 > x0) g.rect(x0, Y(value(p)), x1 - x0 + 0.5, base - Y(value(p)));
    }
    g.fill();
  };
  g.fillStyle = C.ego;
  g.globalAlpha = 0.3;
  area(p => p.total);
  g.globalAlpha = 1;
  area(p => p.reserved);
}
