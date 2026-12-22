// The page around the simulation: situations, clock, mouse and touch, and the rulebook you can edit.
"use strict";

const $ = id => document.getElementById(id);
const make = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const dark = matchMedia("(prefers-color-scheme: dark)"), wide = matchMedia("(min-width: 941px)");
const view = new View($("floor"));
const app = {
  sit: null, sim: null, book: null, traffic: null,
  playing: true, speed: 2, tool: "box", onlyKnown: false,
  why: new Map(),                                 // rule id -> the plan without that rule, if it would be a different one
  open: null, over: null,                         // the rule whose details are open, and the one under the mouse
  next: 0, history: [], contacts: 0, touching: false, hinted: false,
};

// ---- situations ------------------------------------------------------------------------------------------------
function choose(sit, patch = {}) {
  Object.assign(app, { sit, book: new Rulebook(DATA.rulebook, sit.scene.rules), traffic: sit.scene.traffic || "right", open: null, over: null });
  for (const [path, value] of Object.entries(patch)) change(path, value);
  restart();
  drawRules();
  for (const b of $("situations").children) b.setAttribute("aria-pressed", b.value === sit.id);
  remember();
}

function restart() {
  const { sit } = app, scene = { ...sit.scene, traffic: app.traffic };
  app.sim = new Simulation(scene, app.book, { seed: sit.seed, loop: sit.loop, people: sit.people });
  Object.assign(app, { history: [], contacts: 0, touching: false, why: new Map(), next: 0 });
  view.show(app.sim.world);
  think();
  drawSay();
}

/** Is the change this situation offers in force, whether by its button or by hand? */
function tried() {
  const { rules = {}, without = [], traffic } = app.sit.try, get = path => path.split(".").reduce((node, key) => node.get ? node.get(key) : node[key], app.book.rules);
  return Object.entries(rules).every(([path, value]) => get(path) === value) && without.every(id => get(id).off) && (!traffic || app.traffic === traffic);
}

function drawSay() {
  const { sit } = app, on = tried();
  $("say").firstElementChild.textContent = on ? sit.try.then : sit.say;
  $("try").textContent = on ? "Undo" : sit.try.label;
  $("try").classList.toggle("on", on);
}

$("try").onclick = () => {
  const { sit } = app, { rules = {}, without = [], traffic } = sit.try;
  if (tried()) {
    for (const path of Object.keys(rules)) restore(path.split(".")[0]);
    without.forEach(restore);
    if (traffic) change("traffic", sit.scene.traffic || "right");
  } else {
    for (const [path, value] of Object.entries(rules)) change(path, value);
    for (const id of without) change(id + ".off", true);
    if (traffic) change("traffic", traffic);
  }
  edited();
};

// ---- the clock ---------------------------------------------------------------------------------------------------
/** The start of a tick. */
function think() {
  app.sim.think();
  note();
  app.busy = true;                                // this frame has had its share of work
}

/** The visitor changed something: look and plan again at once, also while paused. */
function replan() {
  app.sim.replan();
  note();
}

function note() {
  const { sim, history } = app, r = sim.robot, t = sim.now * TICK;
  const point = { t, reserved: Math.max(0, r.commit - sim.now) * TICK, total: Math.max(0, r.end - sim.now) * TICK };
  if (history.length && history.at(-1).t === t) history[history.length - 1] = point;
  else history.push(point);
  while (history[0].t < t - 62) history.shift();
  if (!sim.planned) app.why = new Map(sim.pausedBy.map(id => [id, null]));
  app.plan = r.steps;
}

/** The counterfactual test, a few rules per frame: would the plan be different without this one? */
function askWhy() {
  const { sim } = app, begin = performance.now();
  if (app.busy) { app.busy = false; return; }
  if (!sim.planned) return;
  const rules = sim.suspects();
  for (const id of app.why.keys()) if (app.book.rules.get(id).off) app.why.delete(id);
  for (let i = 0; i < rules.length && performance.now() - begin < 5; i++) {
    const rule = rules[app.next++ % rules.length], other = sim.without(rule);
    if (other) app.why.set(rule.id, other);
    else app.why.delete(rule.id);
  }
}

let last = 0, written = null;
function frame(now) {
  const seconds = Math.min(0.1, Math.max(0, (now - last) / 1000)), { sim } = app, before = sim.clock;
  last = now;
  let simulated = 0;
  if (app.playing || app.until > sim.clock) {
    simulated = seconds * app.speed;
    let clock = sim.clock + simulated / TICK;
    if (!app.playing) clock = Math.min(clock, app.until);
    while (clock >= sim.now + 1) { sim.advance(); think(); }
    sim.clock = clock;
  }
  askWhy();
  touch();
  const theme = dark.matches ? "dark" : "light", shown = app.over || app.open;
  view.draw(sim, { seconds, simulated: simulated || seconds, theme, ghost: shown && app.why.get(shown), onlyKnown: app.onlyKnown, tool: app.tool });
  drawAhead($("chart"), app.history, sim.clock * TICK, theme);
  drawState();
  requestAnimationFrame(frame);
}

/** Does the moving robot touch somebody? Counted, not hidden. */
function touch() {
  const { sim } = app, at = pose(sim.world, sim.robot, sim.clock), was = pose(sim.world, sim.robot, sim.clock - 0.02);
  const near = room => sim.movers.some(m => { const p = m.during(sim.clock - sim.now); return Math.hypot(p[0] - at[0], p[1] - at[1]) < 0.33 + m.body + room; });
  if (app.touching) app.touching = near(0.15);
  else if (sim.running() && Math.hypot(at[0] - was[0], at[1] - was[1]) > 1e-4 && near(0)) {
    app.touching = true;
    app.contacts++;
    view.ping(at, view.colors.person);
  }
}

function play(on) {
  app.playing = on;
  app.until = 0;
  $("play").innerHTML = on ? '<svg viewBox="0 0 16 16"><path d="M4 3h3v10H4zM9 3h3v10H9z"/></svg>' : '<svg viewBox="0 0 16 16"><path d="M4 2.5v11l9-5.5z"/></svg>';
  $("play").setAttribute("aria-label", on ? "Pause" : "Play");
  $("play").title = (on ? "Pause" : "Play") + " (space)";
}
$("play").onclick = () => play(!app.playing);
$("step").onclick = () => { play(false); app.until = Math.floor(app.sim.clock + 1e-6) + 1; };
$("again").onclick = () => { restart(); play(true); };
addEventListener("keydown", e => {
  if (e.metaKey || e.ctrlKey || e.altKey || e.target.matches("input, button, a")) return;
  const key = { " ": "play", ".": "step", r: "again" }[e.key];
  if (key) { e.preventDefault(); $(key).click(); }
  else if (DATA.situations[+e.key - 1]) choose(DATA.situations[+e.key - 1]);
});

function segment(box, options, current, pick) {
  box.replaceChildren(...options.map(([value, label, title]) => {
    const b = make("button", { type: "button", title: title || "" });
    b.innerHTML = label;
    b.setAttribute("role", "radio");
    if (title) b.setAttribute("aria-label", title);
    b.setAttribute("aria-checked", value === current);
    b.onclick = () => { for (const other of box.children) other.setAttribute("aria-checked", other === b); pick(value); };
    return b;
  }));
  return box;
}

// ---- mouse and touch ---------------------------------------------------------------------------------------------
const floor = $("floor");
let press = null;

function find(e) {
  const { sim } = app, [x, y] = view.toFloor(e.clientX, e.clientY), cell = sim.world.at([x, y]);
  const reach = Math.max(0.5, (e.pointerType === "touch" ? 24 : 14) * view.dpr / view.px);
  const near = sim.movers.map(m => [Math.hypot(...[0, 1].map(i => m.during(sim.clock - sim.now)[i] - [x, y][i])), m]).sort((a, b) => a[0] - b[0])[0];
  return { x, y, cell, person: near && near[0] < reach ? near[1] : null };
}

floor.addEventListener("touchstart", e => {        // over a person a finger drags the person, elsewhere it scrolls the page
  const { clientX, clientY } = e.touches[0];
  if (find({ clientX, clientY, pointerType: "touch" }).person) e.preventDefault();
}, { passive: false });
floor.onpointerdown = e => {
  if (e.button) return;
  press = { ...find(e), from: [e.clientX, e.clientY] };
  floor.setPointerCapture(e.pointerId);
};
floor.onpointermove = e => {
  const at = find(e);
  if (!press) {
    view.hover = e.pointerType === "touch" ? null : at;
    floor.style.cursor = at.person ? "grab" : app.sim.world.places.has(at.cell) ? "pointer" : "default";
    return;
  }
  if (Math.hypot(e.clientX - press.from[0], e.clientY - press.from[1]) > 6) press.moved = true;
  if (press.person && press.moved) {
    floor.style.cursor = "grabbing";
    if (app.sim.hold(press.person, [at.x, at.y])) { used(); replan(); }
  }
};
floor.onpointerup = () => {
  if (!press) return;
  const { person, moved, cell } = press, { sim } = app;
  press = null;
  if (person && person.held) sim.release(person);
  else if (!moved) tap(cell, person);
};
floor.onpointercancel = () => { if (press && press.person) app.sim.release(press.person); press = null; };
floor.onpointerleave = () => { view.hover = null; };

function tap(cell, person) {
  const { sim } = app;
  if (!sim.world.places.has(cell)) return;
  if (sim.world.has(cell, "station")) sim.sendTo(cell);
  else if (app.tool === "person") { if (person) sim.removePerson(person); else if (!sim.addPerson(cell)) return view.ping(cell, view.colors.faint); }
  else if (!sim.toggleBox(cell)) return view.ping(cell, view.colors.faint);
  used();
  replan();
  if (sim.world.boxes.has(cell) && !sim.robot.things.has(cell)) tell("Not in sight, so it does not know yet");
}

let telling = 0;
function tell(text) {
  clearTimeout(telling);
  $("hint").textContent = text;
  $("hint").hidden = false;
  telling = setTimeout(() => { $("hint").hidden = true; }, 2600);
}

/** Until the first click: show that the floor can be clicked, just ahead of the robot. */
function invite() {
  const { sim } = app, ahead = sim.robot.steps.filter(s => s.a !== s.b)[3], beat = Math.floor(performance.now() / 1500);
  if (sim.clock * TICK < 3 || !app.playing) return;
  $("hint").textContent = `${matchMedia("(pointer: coarse)").matches ? "Tap" : "Click"} the floor to drop a box`;
  $("hint").hidden = false;
  if (ahead && beat !== app.beat) { app.beat = beat; view.ping(ahead.b, view.colors.ghost); }
}

function used() {
  app.hinted = true;
  $("hint").hidden = true;
}

// ---- the rulebook ------------------------------------------------------------------------------------------------
const ORIGINAL = new Map(DATA.rulebook.rules.map(r => [r.id, r]));
const KNOBS = { speed: ["Top speed", 0.4, 2, 0.1, "m/s"], sight: ["It sees", 2, 14, 1, "m"] };

/** One change by dotted path, as in the Python `overrides`. `forbid` and `cost` replace each other. */
function change(path, value) {
  const [id, key] = path.split("."), rule = app.book.rules.get(id);
  if (path === "traffic") {
    if (value === app.traffic) return;
    app.traffic = value;
    if (app.sim) { app.sim.setTraffic(value); view.world = app.sim.world; }
  } else if (!rule) app.book.data[id] = value;
  else {
    if (key === "forbid") { delete rule.cost; delete rule.level; delete rule.limit; }
    if (key === "cost") delete rule.forbid;
    rule[key] = value;
  }
}
function restore(id) {
  const rule = app.book.rules.get(id);
  for (const key of Object.keys(rule)) delete rule[key];
  Object.assign(rule, ORIGINAL.get(id));
}

/** After any change of the rules: nothing computed before holds, so think again. */
function edited() {
  app.sim.forget();
  replan();
  drawRules();
  if (app.open) show(app.open);
  drawSay();
  remember();
}

const yaml = value => typeof value === "string" && /[^\w]/.test(value) ? JSON.stringify(value) : String(value);
/** A rule the way it stands in rulebook.yaml. */
function line(rule) {
  const own = Object.keys(ORIGINAL.get(rule.id)).filter(k => !["where", "why"].includes(k));
  const keys = [...new Set([...own, "forbid", "no_stop", "limit", "cost", "level", "where", "why"])].filter(k => k in rule);
  return `- {${keys.map(k => `${k}: ${k === "why" ? JSON.stringify(rule[k]) : yaml(rule[k])}`).join(", ")}}`;
}
const same = rule => !rule.off && line(rule) === line(ORIGINAL.get(rule.id));

function verdict(rule) {
  const speed = "limit" in rule ? rule.limit === "zone" ? "zone limit" : `${rule.limit} m/s` : "";
  return rule.off ? "off" : rule.forbid ? "never" : rule.no_stop ? "never stop" : "cost" in rule ? [`costs ${rule.cost}`, speed].filter(Boolean).join(" · ") : speed;
}

/** Can this rule matter here? Facts about other robots cannot, and without the ones below there is nothing to plan. */
const shown = rule => (rule.where in MAP_FACTS || rule.where in MOVING_FACTS || rule.where in PLACE_FACTS) && !["floor_only", "time"].includes(rule.id);
const news = rule => !SILENT.includes(rule.where);

function drawRules() {
  const groups = new Map(DATA.rulebook.rules.filter(news).map(r => [DATA.groups[r.id], []]));
  for (const rule of app.book.rules.values()) if (shown(rule)) {
    const name = news(rule) ? DATA.groups[rule.id] : "always at work";
    groups.set(name, [...(groups.get(name) || []), rule]);
  }
  $("list").replaceChildren(...[...groups].filter(([, rules]) => rules.length).map(([name, rules]) => make("section", {}, make("h3", { textContent: name }), ...rules.map(ruleRow))),
    make("section", {}, make("h3", { textContent: "the robot and the building" }),
      make("div", { className: "knob" }, make("span", { textContent: "Drives on the" }),
        segment(make("div", { className: "seg" }), [["left", "left"], ["right", "right"]], app.traffic, side => { change("traffic", side); edited(); })),
      ...Object.entries(KNOBS).map(([key, [label, lo, hi, by, unit]]) => slider(label, app.book.data[key], lo, hi, by, unit, v => change(key, v)))));
  written = null;                                  // the new rows do not show yet which rules are at work
  drawChanges();
}

function ruleRow(rule) {
  const open = app.open === rule.id;
  const row = make("div", { className: "rule" });
  row.dataset.id = rule.id;
  row.classList.toggle("off", Boolean(rule.off));
  row.classList.toggle("edited", !same(rule));
  const head = make("button", { type: "button", className: "head" }, make("i"), make("span", { className: "why", textContent: rule.why }), make("span", { className: "what", textContent: verdict(rule) }));
  head.setAttribute("aria-expanded", open);
  head.onclick = () => { app.open = open ? null : rule.id; drawRules(); show(rule.id); $("list").querySelector(`[data-id=${rule.id}] .head`).focus({ preventScroll: true }); };
  const on = make("input", { type: "checkbox", checked: !rule.off, title: "Switch this rule off or on" });
  on.setAttribute("aria-label", "Use the rule: " + rule.why);
  on.onchange = () => { if (on.checked) delete rule.off; else rule.off = true; edited(); };
  row.append(head, make("label", { className: "switch" }, on, make("b")));
  row.onpointerenter = e => { if (e.pointerType === "mouse") app.over = rule.id; };
  row.onpointerleave = () => { app.over = null; };
  if (open) row.append(details(rule));
  return row;
}

function show(id) {
  const row = $("list").querySelector(`[data-id=${id}]`);
  if (wide.matches) row.scrollIntoView({ block: "nearest" });
}

function details(rule) {
  const box = make("div", { className: "details" }), original = ORIGINAL.get(rule.id);
  if ("cost" in rule || rule.forbid) {
    box.append(make("div", { className: "knob" }, make("span", { textContent: "This is" }), segment(make("div", { className: "seg" }),
      [["forbid", "never allowed"], ["cost", "allowed, at a price"]], rule.forbid ? "forbid" : "cost", kind => {
        if (kind === "forbid") change(rule.id + ".forbid", true);
        else if ("cost" in original) restore(rule.id);
        else { change(rule.id + ".cost", 5); change(rule.id + ".level", "efficiency"); }
        edited();
      })));
  }
  if ("cost" in rule) {
    box.append(slider("Price", rule.cost, 0, 20, 1, "", v => { rule.cost = v; }));
    box.append(make("div", { className: "knob" }, make("span", { textContent: "Counts as" }), segment(make("div", { className: "seg" }),
      app.book.data.levels.map(l => [l, l, l === "courtesy" ? "Compared first, whatever the price of the rest" : "Compared when courtesy is equal"]), rule.level, l => { rule.level = l; edited(); })));
  }
  if (typeof rule.limit === "number") box.append(slider("Limit", rule.limit, 0.2, 1.2, 0.1, "m/s", v => { rule.limit = v; }));
  box.append(make("code", { className: "yaml", textContent: line(rule) }), make("p", { className: "ghost" }));
  if (rule.off) box.querySelector("code").classList.add("gone");
  return box;
}

/** While it is dragged only the numbers change; the list is drawn again when it is let go. */
function slider(label, value, lo, hi, by, unit, set) {
  const input = make("input", { type: "range", min: lo, max: hi, step: by, value }), out = make("output", { textContent: `${value} ${unit}` });
  input.setAttribute("aria-label", label);
  input.oninput = () => {
    const v = +(+input.value).toFixed(2);
    set(v);
    out.textContent = `${v} ${unit}`;
    app.sim.forget();
    replan();
    drawChanges();
    const row = input.closest(".rule"), rule = row && app.book.rules.get(row.dataset.id);
    if (rule) {
      row.querySelector("code").textContent = line(rule);
      row.querySelector(".what").textContent = verdict(rule);
      row.classList.toggle("edited", !same(rule));
    }
  };
  input.onchange = remember;
  return make("label", { className: "knob" }, make("span", { textContent: label }), input, out);
}

function drawChanges() {
  const files = new Map(), put = (file, old, now) => files.set(file, [...(files.get(file) || []), ...(old ? [["-", old]] : []), ...(now ? [["+", now]] : [])]);
  for (const rule of app.book.rules.values()) if (!same(rule)) put("saplan/rulebook.yaml", line(ORIGINAL.get(rule.id)), rule.off ? "" : line(rule));
  for (const key of Object.keys(KNOBS)) if (app.book.data[key] !== DATA.rulebook[key]) put("saplan/rulebook.yaml", `${key}: ${DATA.rulebook[key]}`, `${key}: ${app.book.data[key]}`);
  if (app.traffic !== (app.sit.scene.traffic || "right")) put(app.sit.file || "the scene", app.sit.scene.traffic ? `traffic: ${app.sit.scene.traffic}` : "", `traffic: ${app.traffic}`);
  $("changes").hidden = !files.size;
  $("changes").querySelector("pre").replaceChildren(...[...files].flatMap(([file, lines]) => [make("b", { textContent: file }),
    ...lines.map(([sign, text]) => make(sign === "+" ? "ins" : "del", { textContent: `${sign} ${text.replace(/^- /, "")}` }))]));
}

$("undo").onclick = () => {
  for (const id of ORIGINAL.keys()) restore(id);
  for (const key of Object.keys(KNOBS)) app.book.data[key] = DATA.rulebook[key];
  change("traffic", app.sit.scene.traffic || "right");
  edited();
};
$("share").onclick = async () => {
  try { await navigator.clipboard.writeText(location.href); $("share").textContent = "Copied"; } catch { $("share").textContent = "Copy it from the address bar"; }
  setTimeout(() => { $("share").textContent = "Copy link"; }, 1500);
};

// ---- the address holds the situation and the changes, so that a rulebook can be sent to somebody ----------------------
function remember() {
  const out = [app.sit.id];
  for (const rule of app.book.rules.values()) if (!same(rule)) {
    if (rule.off) out.push(rule.id + ".off=true");
    for (const key of ["forbid", "cost", "level", "limit"]) if (key in rule && rule[key] !== ORIGINAL.get(rule.id)[key]) out.push(`${rule.id}.${key}=${rule[key]}`);
  }
  for (const key of Object.keys(KNOBS)) if (app.book.data[key] !== DATA.rulebook[key]) out.push(`${key}=${app.book.data[key]}`);
  if (app.traffic !== (app.sit.scene.traffic || "right")) out.push("traffic=" + app.traffic);
  try { history.replaceState(null, "", "#" + out.join("&")); } catch { /* some browsers refuse this for local files */ }
}

/** The plan without the open rule, in words. The same way at another time leaves nothing orange to see. */
function instead(other) {
  const { sim } = app, moves = plan => plan.steps.filter(s => s.t1 > sim.clock && s.a !== s.b), mine = moves(sim.robot), its = moves(other);
  if (!its.length) return "Without this rule it would stay where it is.";
  if (mine.map(s => s.b).join() !== its.map(s => s.b).join()) return "Orange: what it would do now without this rule.";
  const sooner = (mine.at(-1).t1 - its.at(-1).t1) * TICK;
  return `Without this rule: the same way, ${sooner ? `${Math.abs(sooner)} s ${sooner > 0 ? "sooner" : "later"}` : "but with other timing"}.`;
}

/** Only what the page itself could have written is taken from the address. */
function recall() {
  const [id, ...changes] = decodeURIComponent(location.hash.slice(1)).split("&"), patch = {};
  for (const [path, text = ""] of changes.map(c => c.split("="))) {
    const [name, key] = path.split("."), number = Math.min(100, Math.max(0, parseFloat(text)));
    if (path === "traffic" && ["left", "right"].includes(text)) patch.traffic = text;
    else if (name in KNOBS && !key && number >= KNOBS[name][1]) patch[name] = Math.min(number, KNOBS[name][2]);
    else if (!ORIGINAL.has(name) || !shown(ORIGINAL.get(name))) continue;
    else if (["off", "forbid"].includes(key) && text === "true") patch[path] = true;
    else if (key === "level" && DATA.rulebook.levels.includes(text)) patch[path] = text;
    else if (["cost", "limit"].includes(key) && number >= (key === "limit" ? 0.2 : 0)) patch[path] = number;
  }
  choose(DATA.situations.find(s => s.id === id) || DATA.situations[0], patch);
}
addEventListener("hashchange", recall);

// ---- what changes from moment to moment ------------------------------------------------------------------------------
function write(node, text) { if (node.textContent !== text) node.textContent = text; }
function drawState() {
  const { sim, why } = app, r = sim.robot, ids = [...app.book.rules.keys()].filter(id => why.has(id));
  const goal = r.goal === null ? "" : Object.keys(sim.world.stations).find(k => sim.world.stations[k] === r.goal);
  const time = Math.floor(sim.clock * TICK);
  write($("status"), [`${Math.floor(time / 60)}:${String(time % 60).padStart(2, "0")}`, `${r.done} ${r.done === 1 ? "errand" : "errands"}`,
    app.contacts ? `${app.contacts} ${app.contacts === 1 ? "contact" : "contacts"}` : ""].filter(Boolean).join("  ·  "));
  $("status").classList.toggle("bad", app.contacts > 0);
  const point = app.history.at(-1);
  if (!app.hinted) invite();
  write($("look"), r.goal === null || r.cell === r.goal && !sim.running() ? "" : `${point.total.toFixed(1)} s`);
  if (ids.join() !== written) {
    written = ids.join();
    for (const row of $("list").querySelectorAll(".rule")) row.classList.toggle("on", why.has(row.dataset.id));
    $("because").replaceChildren(...ids.map(id => make("span", { textContent: app.book.rules.get(id).why })));
  }
  const shownRule = app.over || app.open, text = $("list").querySelector(".details .ghost");
  if (text) {
    const rule = app.book.rules.get(app.open), other = why.get(app.open);
    write(text, rule.off ? "Switched off: as if the line were not in the file." : other ? instead(other) : why.has(app.open) ? "This rule has just stopped it." : "Right now it would do the same without it.");
    text.classList.toggle("on", text.textContent.startsWith("Orange"));
  }
}

// ---- go ------------------------------------------------------------------------------------------------------------
$("situations").append(...DATA.situations.map((s, i) => make("button", { type: "button", value: s.id, textContent: s.title, title: `${s.title} (${i + 1})`, onclick: () => choose(s) })));
segment($("speed"), [[0.5, "½×"], [1, "1×"], [2, "2×"], [4, "4×"]], app.speed, v => { app.speed = v; });
segment($("tool"), [["box", '<svg viewBox="0 0 16 16"><path fill="none" stroke="currentColor" stroke-width="1.5" d="M3 3h10v10H3zM5 5l6 6M11 5l-6 6"/></svg><span class="word"> Box</span>', "Click the floor to drop or remove a box"],
  ["person", '<svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="4.2" fill="none" stroke="currentColor" stroke-width="3"/></svg><span class="word"> Person</span>', "Click the floor to add a person"]], app.tool, v => { app.tool = v; });
$("onlyknown").onclick = () => { app.onlyKnown = !app.onlyKnown; $("onlyknown").setAttribute("aria-pressed", app.onlyKnown); };
play(true);
recall();
requestAnimationFrame(now => { last = now; frame(now); });
