// Lays out real graphs with the app's own force code (src/lib/forces.ts) and measures them, so a
// change to the layout can be compared with the one before on identical nodes and links.
//
//   node scripts/layout-eval.ts [data folder] [--json out.json] [--set key=value ...]
//
// The scenarios follow what the app draws: the whole map at the steps of the detail slider, a larger
// scope, and explorations from one or two hubs (strength.ts chooses the links in every case). Each
// layout is fitted to a 1440 x 900 screen as the app fits it, then measured in screen pixels, so a
// layout that is merely larger is drawn smaller and gains nothing. `--set` overrides a layout
// setting (forces.ts, GraphSettings), for example --set hubCharge=0 for the layout without room for hubs.
import { readFileSync, writeFileSync } from "node:fs";
import { performance } from "node:perf_hooks";
import { DEFAULT_SETTINGS, makeSimulation, screenDiameter, seed, separate, setLargestTopic,
  type GraphSettings, type SimLink, type SimNode } from "../src/lib/forces.ts";
import { chooseLabels } from "../src/lib/labels.ts";
import { drawnLinks, rankPartners, shownOf, pairKey } from "../src/lib/strength.ts";
import type { Edge } from "../src/lib/types.ts";

const args = process.argv.slice(2);
const folder = args.find((a) => !a.startsWith("--") && !args[args.indexOf(a) - 1]?.startsWith("--")) ?? "public/data";
const jsonOut = args.includes("--json") ? args[args.indexOf("--json") + 1] : null;
const overrides: Partial<GraphSettings> = {};
/** How hot a layout that keeps known positions starts (layout.worker.ts, "start" without settle). */
const REHEAT = Number(process.env.REHEAT ?? 0.5);
/** In an exploration (as GraphView): room for hubs as a share of the map's (EXPLORATION_HUB), how
 *  strongly placed items move on (EXPLORATION_HEAT), and whether they are pinned instead (PIN=1,
 *  the app before 2026-12-05). */
const FOCUS_HUB_SHARE = Number(process.env.FOCUS_HUB_SHARE ?? 0.5);
const FOCUS_HEAT = Number(process.env.FOCUS_HEAT ?? 0.3);
const PIN = Number(process.env.PIN ?? 0);
const SEEDS = args.includes("--seeds") ? Number(args[args.indexOf("--seeds") + 1]) : 3;
args.forEach((a, i) => { if (a === "--set") { const [k, v] = args[i + 1].split("="); (overrides as Record<string, number>)[k] = Number(v); } });

// The screen and the view's constants (GraphView.svelte).
const W = 1440, H = 900 - 110, PAD = 50, AXIS_MARGIN = 36;
const NODE_ROOM = { full: 2.5, focused: 12 };

type Entity = { id: string; label: string; type: string; occurrences: { passage_id: string }[] };
const entities: Entity[] = JSON.parse(readFileSync(`${folder}/entities.json`, "utf8"));
/** An export file, joined from its parts if it was split (web_export.split_large). */
function readList<T>(name: string): T[] {
  const value = JSON.parse(readFileSync(`${folder}/${name}`, "utf8"));
  return Array.isArray(value?.split_parts) ? value.split_parts.flatMap((part: string) => JSON.parse(readFileSync(`${folder}/${part}`, "utf8"))) : value;
}
const edges: Edge[] = readList<Edge>("edges.json");
const site = JSON.parse(readFileSync(`${folder}/site.json`, "utf8"));
const visibleTypes = new Set<string>(site.entity_types.filter((t: { visible_by_default: boolean }) => t.visible_by_default).map((t: { type: string }) => t.type));
const lifespanType: string = site.lifespan_type;
const byId = new Map(entities.map((e) => [e.id, e]));
const passages = new Map(entities.map((e) => [e.id, new Set(e.occurrences.map((o) => o.passage_id)).size]));
setLargestTopic(Math.max(...passages.values()));
const inView = edges.filter((e) => visibleTypes.has(byId.get(e.source)!.type) && visibleTypes.has(byId.get(e.target)!.type));
const ranked = rankPartners(inView, (id) => passages.get(id) ?? 0);
const topics = [...new Set(inView.flatMap((e) => [e.source, e.target]))].sort((a, b) => passages.get(b)! - passages.get(a)! || a.localeCompare(b));
const named = (id: string) => byId.get(id)?.label ?? id;

interface Scenario { name: string; mode: "full" | "focused"; nodes: string[]; links: Edge[]; root?: string }

function mapScenario(name: string, size: number, level: number): Scenario {
  const scope = new Set(topics.slice(0, size));
  const links = drawnLinks(inView.filter((e) => scope.has(e.source) && scope.has(e.target)), level);
  return { name, mode: "full", nodes: [...new Set(links.flatMap((e) => [e.source, e.target]))], links };
}

/** An exploration from some items at a level: their partners, and the map's links among what is shown. */
function exploration(name: string, roots: string[], level: number): Scenario {
  const shown = new Set(roots), chosen = new Map<string, Edge>();
  for (const id of roots) {
    const partners = ranked.get(id) ?? [];
    for (const p of partners.slice(0, shownOf(partners, level))) { shown.add(p.id); for (const e of p.edges) chosen.set(e.id, e); }
  }
  // Between the others: what the calm map draws between them (strength.ts at the map's level).
  for (const e of drawnLinks(inView.filter((e) => shown.has(e.source) && shown.has(e.target)), 0.1)) chosen.set(e.id, e);
  const links = [...chosen.values()].filter((e) => shown.has(e.source) && shown.has(e.target));
  return { name, mode: "focused", nodes: [...shown], links, root: roots[0] };
}

const top = (label: string) => entities.find((e) => e.label === label)!.id;
/** The whole map at a level with one hub's own slider raised (state.svelte.ts, applyShares). */
function hubOnMap(name: string, size: number, mapLevel: number, hub: string, level: number): Scenario {
  const scope = new Set(topics.slice(0, size));
  const base = drawnLinks(inView.filter((e) => scope.has(e.source) && scope.has(e.target)), mapLevel);
  const partners = ranked.get(hub) ?? [];
  const chosen = new Map<string, Edge>();
  for (const p of partners.slice(0, shownOf(partners, level))) for (const e of p.edges) chosen.set(e.id, e);
  const links = [...base.filter((e) => e.source !== hub && e.target !== hub), ...chosen.values()];
  return { name, mode: "full", nodes: [...new Set(links.flatMap((e) => [e.source, e.target]))], links, root: hub };
}
const scenarios: Scenario[] = [
  mapScenario("map, most discussed, step 1", 150, 0.1),
  mapScenario("map, most discussed, step 4", 150, 0.4),
  mapScenario("map, more (450), step 4", 450, 0.4),
  mapScenario("map, all, step 2", 100000, 0.2),
  exploration("exploration: Aquinas, step 4", [top("Thomas Aquinas")], 0.4),
  exploration("exploration: Aquinas and Aristotle, step 4", [top("Thomas Aquinas"), top("Aristotle")], 0.4),
  exploration("exploration: Augustine, Avicenna, Albert, step 4", [top("Christian Augustine"), top("Avicenna"), top("Albert the Great")], 0.4),
  exploration("exploration: a concept (soul), step 4", [top("soul")], 0.4),
];

const settings: GraphSettings = { ...DEFAULT_SETTINGS, ...overrides, aspect: W / H };

function plannedZoom(n: number, mode: "full" | "focused") {
  const zoom = (W - 2 * AXIS_MARGIN) / (215 * Math.sqrt(Math.max(1, n)));
  return mode === "focused" ? Math.min(1, zoom) : zoom;
}

/** The same nodes in another order: the starting spiral (forces.ts, seed) follows the order. */
function shuffled<T>(list: T[], seedNo: number): T[] {
  if (!seedNo) return list;
  let state = seedNo * 2654435761 >>> 0;
  const rand = () => ((state = (state * 1664525 + 1013904223) >>> 0) / 2 ** 32);
  const out = [...list];
  for (let i = out.length - 1; i > 0; i--) { const j = Math.floor(rand() * (i + 1)); [out[i], out[j]] = [out[j], out[i]]; }
  return out;
}

function layOut(s: Scenario, known = new Map<string, { x: number; y: number }>(), seedNo = 0) {
  const zoom = plannedZoom(s.nodes.length, s.mode);
  const nodes: SimNode[] = shuffled(s.nodes, seedNo).map((id) => {
    const size = screenDiameter(passages.get(id) ?? 1, settings.nodeSize, byId.get(id)?.type === lifespanType, zoom);
    const r = (size / 2 + NODE_ROOM[s.mode] * (settings.gap / 12)) / zoom;
    return { id, r, keep: r };
  });
  const links: SimLink[] = s.links.map((e) => ({ id: e.id, source: e.source, target: e.target }));
  const fresh = seed(nodes, links, known, s.mode === "focused" ? settings.linkDistance : 0) > 0.5;
  if (s.mode === "focused" && fresh && s.root) { const r = nodes.find((n) => n.id === s.root)!; r.x = r.fx = 0; r.y = r.fy = 0; }
  if (!fresh && PIN) for (const n of nodes) if (known.has(n.id) && s.mode === "focused") { n.fx = n.x; n.fy = n.y; }
  const t0 = performance.now();
  // As the view does: room for hubs on the whole map, at half strength in an exploration (GraphView.svelte).
  const sim = makeSimulation(nodes, links, { ...settings, hubCharge: settings.hubCharge! * (s.mode === "full" ? 1 : FOCUS_HUB_SHARE), hubRoom: s.mode === "full" ? settings.hubRoom : 0 });
  // As settle (forces.ts) does, counting the steps.
  sim.alpha(fresh ? 1 : s.mode === "focused" ? FOCUS_HEAT : REHEAT);
  let ticks = 0;
  for (; ticks < 400 && sim.alpha() > sim.alphaMin(); ticks++) sim.tick();
  separate(nodes);
  return { nodes, links, ms: performance.now() - t0, ticks };
}

const cross = (a: number[], b: number[], c: number[], d: number[]) => {
  const o = (p: number[], q: number[], r: number[]) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
  return o(a, b, c) * o(a, b, d) < 0 && o(c, d, a) * o(c, d, b) < 0;
};

function measure(s: Scenario, out: ReturnType<typeof layOut>) {
  const { nodes, links } = out;
  const xs = nodes.map((n) => n.x!), ys = nodes.map((n) => n.y!);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  // Fitted as the app fits a fresh layout; nodes are drawn at the size this zoom gives them.
  const zoom = Math.min(s.mode === "focused" ? 1 : Infinity, (W - 2 * PAD) / Math.max(1, x1 - x0), (H - 2 * PAD) / Math.max(1, y1 - y0));
  const pos = new Map(nodes.map((n) => [n.id, [(n.x! - (x0 + x1) / 2) * zoom + W / 2, (n.y! - (y0 + y1) / 2) * zoom + H / 2]]));
  const radius = new Map(nodes.map((n) => [n.id, screenDiameter(passages.get(n.id) ?? 1, 1, byId.get(n.id)?.type === lifespanType, zoom) / 2]));
  const deg = new Map<string, Set<string>>();
  for (const e of links) for (const [a, b] of [[e.source, e.target], [e.target, e.source]] as const) {
    const id = typeof a === "object" ? (a as SimNode).id : a, other = typeof b === "object" ? (b as SimNode).id : b;
    if (!deg.has(id)) deg.set(id, new Set()); deg.get(id)!.add(other);
  }
  const seg = links.map((e) => [pos.get((e.source as SimNode).id)!, pos.get((e.target as SimNode).id)!, (e.source as SimNode).id, (e.target as SimNode).id] as const);
  // Edge crossings: every pair of links without a shared end.
  let crossings = 0;
  for (let i = 0; i < seg.length; i++) for (let j = i + 1; j < seg.length; j++) {
    const [a, b, ia, ib] = seg[i], [c, d, ic, id] = seg[j];
    if (ia === ic || ia === id || ib === ic || ib === id) continue;
    if (Math.max(a[0], b[0]) < Math.min(c[0], d[0]) || Math.max(c[0], d[0]) < Math.min(a[0], b[0])) continue;
    if (cross(a, b, c, d)) crossings++;
  }
  // Node overlaps, as drawn.
  let overlaps = 0;
  const ids = nodes.map((n) => n.id);
  for (let i = 0; i < ids.length; i++) for (let j = i + 1; j < ids.length; j++) {
    const p = pos.get(ids[i])!, q = pos.get(ids[j])!;
    if (Math.hypot(p[0] - q[0], p[1] - q[1]) < radius.get(ids[i])! + radius.get(ids[j])!) overlaps++;
  }
  // Labels the app can write without overlap (labels.ts), and how many of the ten largest get one.
  const list = nodes.map((n) => {
    const [x, y] = pos.get(n.id)!, p = passages.get(n.id) ?? 1;
    return { id: n.id, x, y, r: radius.get(n.id)!, text: named(n.id), font: 10.5 + Math.min(2.5, Math.sqrt(p) / 3), priority: p * (byId.get(n.id)?.type === lifespanType ? 1.35 : 1) };
  });
  const labels = chooseLabels(list, W, H);
  // Hubs: the five with most partners in view.
  const hubs = [...deg].sort((a, b) => b[1].size - a[1].size || a[0].localeCompare(b[0])).slice(0, 5).map(([id]) => id);
  const lengths = seg.map(([a, b]) => Math.hypot(a[0] - b[0], a[1] - b[1])).sort((a, b) => a - b);
  const median = lengths[Math.floor(lengths.length / 2)] || 1;
  let hubGap = Infinity;
  for (let i = 0; i < hubs.length; i++) for (let j = i + 1; j < hubs.length; j++) {
    const p = pos.get(hubs[i])!, q = pos.get(hubs[j])!;
    hubGap = Math.min(hubGap, Math.hypot(p[0] - q[0], p[1] - q[1]));
  }
  // Angular resolution around each hub: smallest gap between its links, as a share of the even gap.
  const angular = hubs.map((h) => {
    const [hx, hy] = pos.get(h)!;
    const a = [...deg.get(h)!].map((o) => { const [x, y] = pos.get(o)!; return Math.atan2(y - hy, x - hx); }).sort((p, q) => p - q);
    let gaps = a.map((v, i) => (i ? v - a[i - 1] : v + 2 * Math.PI - a[a.length - 1]));
    gaps = gaps.sort((p, q) => p - q);
    // The median gap, a share of 2 pi / d: 1 for evenly spread links, small when they bunch.
    return gaps[Math.floor(gaps.length / 2)] / ((2 * Math.PI) / a.length);
  });
  // Crowding: nodes per 80 px cell, the 95th percentile over occupied cells and the fullest.
  const cell = 80, grid = new Map<string, number>();
  for (const [x, y] of pos.values()) { const k = `${Math.floor(x / cell)},${Math.floor(y / cell)}`; grid.set(k, (grid.get(k) ?? 0) + 1); }
  const counts = [...grid.values()].sort((a, b) => a - b);
  // How much of each hub's neighbourhood lies within another hub's: neighbours of hub A that are
  // nearer to hub B than to A, for hubs whose neighbours differ.
  let intruders = 0, considered = 0;
  for (const a of hubs) for (const b of hubs) {
    if (a === b) continue;
    const pa = pos.get(a)!, pb = pos.get(b)!;
    for (const o of deg.get(a)!) {
      if (deg.get(b)!.has(o) || o === b) continue;
      const po = pos.get(o)!;
      considered++;
      if (Math.hypot(po[0] - pb[0], po[1] - pb[1]) < Math.hypot(po[0] - pa[0], po[1] - pa[1])) intruders++;
    }
  }
  // The ball: how far the root's partners lie from it (median, screen px) against the radius of a disk
  // that gives each of them room for itself and its name (about 28 px across): below 1 they are packed.
  let rootSpread = NaN;
  if (s.root && deg.has(s.root)) {
    const [hx, hy] = pos.get(s.root)!;
    const d = [...deg.get(s.root)!].map((o) => { const [x, y] = pos.get(o)!; return Math.hypot(x - hx, y - hy); }).sort((a, b) => a - b);
    rootSpread = +(d[Math.floor(d.length / 2)] / (Math.sqrt(d.length / Math.PI) * 28 * 0.7)).toFixed(2);
  }
  return {
    rootSpread,
    nodes: nodes.length, links: links.length, zoom: +zoom.toFixed(3),
    crossings, crossingsPerLink: +(crossings / Math.max(1, links.length)).toFixed(2),
    overlaps, labels: labels.size, hubLabels: hubs.filter((h) => labels.has(h)).length,
    hubGapToMedianLink: +(hubGap / median).toFixed(2),
    angularResolution: +(angular.reduce((s, v) => s + v, 0) / angular.length).toFixed(2),
    medianLink: +median.toFixed(0), longestLink: +lengths.at(-1)!.toFixed(0),
    crowd95: counts[Math.floor(counts.length * 0.95)], crowdMax: counts.at(-1)!, cellsUsed: counts.length,
    misplaced: +(intruders / Math.max(1, considered)).toFixed(3),
    hubs: hubs.map(named).join(", "),
    ms: +out.ms.toFixed(0), ticks: out.ticks,
  };
}

/** How far nodes that were already there move when the map grows from step 1 to step 4 (screen px at the step-1 fit). */
function stability() {
  const a = mapScenario("", 150, 0.1), b = mapScenario("", 150, 0.4);
  const first = layOut(a);
  const known = new Map(first.nodes.map((n) => [n.id, { x: n.x!, y: n.y! }]));
  const second = layOut(b, known);
  const xs = first.nodes.map((n) => n.x!), ys = first.nodes.map((n) => n.y!);
  const zoom = Math.min((W - 2 * PAD) / (Math.max(...xs) - Math.min(...xs)), (H - 2 * PAD) / (Math.max(...ys) - Math.min(...ys)));
  const moved = second.nodes.filter((n) => known.has(n.id)).map((n) => Math.hypot(n.x! - known.get(n.id)!.x, n.y! - known.get(n.id)!.y) * zoom).sort((p, q) => p - q);
  const after = measure(b, second);
  return { crossingsAfter: after.crossings, labelsAfter: after.labels, kept: moved.length, medianMove: +moved[Math.floor(moved.length / 2)].toFixed(0), p90Move: +moved[Math.floor(moved.length * 0.9)].toFixed(0), ms: +second.ms.toFixed(0) };
}

// The layout starts from the same seeds every time (forces.ts, seed) and d3-force is deterministic
// for a given start, so every run of this script gives the same numbers.
// Every scenario is laid out from SEEDS starting orders; the numbers are the means.
function averaged(s: Scenario) {
  const runs = Array.from({ length: SEEDS }, (_, i) => measure(s, layOut(s, undefined, i)));
  const out: Record<string, number | string> = { ...runs[0] };
  for (const key of Object.keys(runs[0]) as (keyof typeof runs[0])[]) {
    if (typeof runs[0][key] === "number") out[key] = +(runs.reduce((sum, r) => sum + (r[key] as number), 0) / runs.length).toFixed(key === "zoom" ? 3 : 2);
  }
  return out;
}
function pickOf(m: ReturnType<typeof measure>) {
  return { nodes: m.nodes, crossings: m.crossings, overlaps: m.overlaps, labels: m.labels, hubGap: m.hubGapToMedianLink, misplaced: m.misplaced, crowd95: m.crowd95, crowdMax: m.crowdMax, spread: m.rootSpread };
}
/**
 * What a visit does to the layout: a sequence of pictures, each laid out from the places of the one
 * before (as GraphView keeps them), measured at the end against a fresh layout of the last picture.
 */
function dump(name: string, out: ReturnType<typeof layOut>, root?: string) {
  if (!process.env.DUMP) return;
  const file = `${process.env.DUMP}/${name.replace(/[^a-z0-9]+/gi, "_")}.json`;
  writeFileSync(file, JSON.stringify({ root, nodes: out.nodes.map((n) => ({ id: n.id, x: n.x, y: n.y, r: n.r })),
    links: out.links.map((l) => [(l.source as SimNode).id, (l.target as SimNode).id]) }));
}
function history(name: string, steps: Scenario[]) {
  let known = new Map<string, { x: number; y: number }>(), out!: ReturnType<typeof layOut>;
  const moves: number[] = [];
  for (const st of steps) {
    out = layOut(st, known);
    // How far items already on screen moved, in px at this picture's fit.
    const xs = out.nodes.map((n) => n.x!), ys = out.nodes.map((n) => n.y!);
    const zoom = Math.min(st.mode === "focused" ? 1 : Infinity, (W - 2 * PAD) / Math.max(1, Math.max(...xs) - Math.min(...xs)), (H - 2 * PAD) / Math.max(1, Math.max(...ys) - Math.min(...ys)));
    // Relative to the kept items' own middle: a shift of the whole picture is taken up by the camera's fit.
    const kept = out.nodes.filter((n) => known.has(n.id));
    const dx = kept.reduce((v, n) => v + n.x! - known.get(n.id)!.x, 0) / Math.max(1, kept.length), dy = kept.reduce((v, n) => v + n.y! - known.get(n.id)!.y, 0) / Math.max(1, kept.length);
    for (const n of kept) moves.push(Math.hypot(n.x! - known.get(n.id)!.x - dx, n.y! - known.get(n.id)!.y - dy) * zoom);
    const next = new Map(known);
    for (const n of out.nodes) next.set(n.id, { x: n.x!, y: n.y! });
    known = next;
  }
  dump(name, out, steps.at(-1)!.root);
  const last = steps.at(-1)!, pick = pickOf;
  moves.sort((a, b) => a - b);
  return { history: name, ...pick(measure(last, out)), move50: +(moves[Math.floor(moves.length / 2)] ?? 0).toFixed(0), move90: +(moves[Math.floor(moves.length * 0.9)] ?? 0).toFixed(0), fresh: JSON.stringify(pick(measure(last, layOut(last)))) };
}
if (process.env.HISTORY) {
  const m1 = mapScenario("", 150, 0.1), m4 = mapScenario("", 150, 0.4), more = mapScenario("", 450, 0.4);
  const aq = exploration("", [top("Thomas Aquinas")], 0.4), aq2 = exploration("", [top("Thomas Aquinas"), top("Aristotle")], 0.4);
  const aq3 = exploration("", [top("Thomas Aquinas"), top("Aristotle"), top("Christian Augustine")], 0.4);
  console.log(`REHEAT ${REHEAT} FOCUS_HUB_SHARE ${FOCUS_HUB_SHARE} FOCUS_HEAT ${FOCUS_HEAT} PIN ${PIN} ${JSON.stringify(overrides)}`);
  console.table([
    history("map: step 1, 4, 1, more, 1", [m1, m4, m1, more, m1]),
    history("map: step 1, more", [m1, more]),
    history("exploration: Aquinas, + Aristotle, + Augustine", [aq, aq2, aq3]),
  ]);
  process.exit(0);
}
if (process.env.HUBS) {
  // The ball: one hub's slider raised on the calm map, laid out from the map's places as the app does.
  const m0 = mapScenario("", 150, 0);
  const rows = [];
  for (const [label, level] of [["Aristotle", 0.6], ["Aristotle", 1], ["Plato", 0.6], ["Thomas Aquinas", 0.6]] as const) {
    const h = history(`map step 0, ${label} at step ${level * 10}`, [m0, hubOnMap("", 150, 0, top(label), level)]);
    rows.push(h);
  }
  for (const [label, level] of [["Aristotle", 0.6], ["Plato", 1]] as const) {
    const ex = exploration("", [top(label)], level);
    rows.push({ history: `exploration: ${label} at step ${level * 10}`, ...pickOf(measure(ex, layOut(ex))) });
  }
  console.log(`settings: ${JSON.stringify(overrides)}`);
  console.table(rows.map(({ fresh, ...r }: Record<string, unknown>) => r));
  process.exit(0);
}
const results = scenarios.map((s) => ({ scenario: s.name, ...averaged(s) }));
const steady = stability();
console.log(`settings: ${JSON.stringify(overrides)}`);
console.table(results.map(({ hubs, ...r }) => r));
console.log("hubs:", results.map((r) => `${r.scenario}: ${r.hubs}`).join("\n      "));
console.log("map step 1 -> step 4, nodes kept:", steady);
if (jsonOut) writeFileSync(jsonOut, JSON.stringify({ settings: overrides, results, stability: steady }, null, 1));
