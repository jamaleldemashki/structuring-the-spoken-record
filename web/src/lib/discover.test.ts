import { test } from "node:test";
import assert from "node:assert/strict";
import { AtlasGraph, connect, weight } from "./discover/atlas.ts";
import type { Atlas, AtlasNode, Centuries, ConceptsInTime, Genealogy } from "./discover/data.ts";
import type { Edge } from "./types.ts";
import { alike, cosine, evidenceOf, radius, score } from "./discover/fingerprints.ts";
import { family } from "./discover/genealogy.ts";
import { freeLabels, swarm } from "./discover/layout.ts";
import { company, outcome, rowsOf, share, stats, streamPath } from "./discover/time.ts";

test("genealogy puts predecessors left and successors right, nearest step wins", () => {
  const line = (earlier: string, later: string): Genealogy["lines"][number] =>
    ({ earlier, later, subject: later, predicate: "influenced_by", kind: "builds_on", evidence: ["p"] });
  const lines = [line("plato", "aristotle"), line("aristotle", "aquinas"), line("aquinas", "eckhart"), line("plato", "aquinas")];
  const f = family(lines, "aquinas");
  assert.equal(f.step.get("aristotle"), -1);
  assert.equal(f.step.get("plato"), -1, "reached in one step directly, not two through Aristotle");
  assert.equal(f.step.get("eckhart"), 1);
  assert.equal(f.columns.map(([d]) => d).join(","), "-1,0,1");
});

test("a busy column keeps the thinkers with most relations", () => {
  const lines = Array.from({ length: 12 }, (_, i) => ({ earlier: "x", later: `s${i}`, subject: `s${i}`, predicate: "student_of", kind: "builds_on" as const, evidence: [] }));
  lines.push({ earlier: "s11", later: "z", subject: "z", predicate: "student_of", kind: "builds_on", evidence: [] });
  const f = family(lines, "x", 1, 3);
  assert.equal(f.columns.find(([d]) => d === 1)![1].length, 3);
  assert.ok(f.step.has("s11"), "the one with an extra relation stays");
});

test("fingerprint scores: no evidence sits on the baseline, shapes compare by cosine", () => {
  const area = (archive: number, passages: number) => ({ archive, episodes: archive / 2, weight: 1, passages, concepts: [], evidence: [] });
  assert.equal(score(area(-1.5, 0), "archive"), 0);
  assert.equal(evidenceOf(area(1, 2), 3), "thin");
  assert.equal(evidenceOf(area(1, 3), 3), "ok");
  assert.ok(Math.abs(cosine([1, 0], [2, 0]) - 1) < 1e-9 && Math.abs(cosine([1, 0], [-1, 0]) + 1) < 1e-9);
  assert.ok(radius(5, 100) === radius(2, 100) && radius(0, 100) > radius(-1, 100));
  const data = { people: { a: { passages: 5, areas: [area(1, 5), area(-1, 5)] }, b: { passages: 5, areas: [area(1, 5), area(-1, 5)] },
    c: { passages: 5, areas: [area(-1, 5), area(1, 5)] } } } as never;
  assert.deepEqual(alike(data, "a", "archive").map((x) => x.id), ["b", "c"]);
});

test("concepts in time: shares of a period's passages, filtered by school", () => {
  const data = { periods: [{ key: "a", label: "A", start: 0, end: 1 }, { key: "b", label: "B", start: 1, end: 2 }],
    passages: { p1: ["e1", { "0": 1 }, ["soul"], ["x"], ["sch"]], p2: ["e1", { "0": 0.5, "1": 0.5 }, ["soul", "will"], ["x", "y"], []],
      p3: ["e2", { "1": 1 }, ["will"], ["y"], []] }, people_period: { x: 0, y: 1 } } as unknown as ConceptsInTime;
  const rows = rowsOf(data), st = stats(data, rows);
  assert.deepEqual(st.N, [1.5, 1.5]);
  assert.equal(share(st, "soul", 0), 1);
  assert.ok(Math.abs(share(st, "will", 1) - 1) < 1e-9);
  assert.deepEqual(stats(data, rows, "sch").N, [1, 0]);
  assert.deepEqual(company(st, "soul", 1, 5), [], "named together only half a passage: not company");
  assert.ok(streamPath([10, 20], [1, 2], [3, 4], 2).startsWith("M") && streamPath([10, 20], [1, 2], [3, 4], 2).endsWith("Z"));
});

test("the outcome of a wording test follows its two p-values", () => {
  const t = (p: number, control: number | null) => ({ a: 0, b: 1, sentences_a: 6, sentences_b: 6, distance: 0.1, p, control, shared_episodes: 0 });
  assert.equal(outcome(t(0.2, 0.01)), "same");
  assert.equal(outcome(t(0.01, null)), "differs");
  assert.equal(outcome(t(0.01, 0.3)), "general");
  assert.equal(outcome(t(0.01, 0.01)), "beyond");
});

function atlas(edges: Atlas["edges"], broad: string[] = []): Atlas {
  const node = (id: string, region: number): AtlasNode => ({ id, kind: "c", x: 0, y: 0, passages: 5, region, membership: {}, periods: [], schools: [],
    evidence: [], stability: 0, participation: 0, beyond: 0, betweenness_rank: 0, broad: broad.includes(id), degree: 2, sides: [[region, 1]] });
  return { nodes: ["a", "b", "c", "d", "hub"].map((id, i) => node(id, i % 2)), edges, regions: [], subregions: [], area_labels: {}, bridges: [], groups: [],
    link_ratio: {}, configurations: 1, top: 1, min_passages: 1, kept: 1, neighbours: 1, resolution: 1, unplaced: 0, overlap_configurations: 0, overlap_betweenness: 0,
    connect: { strong_link: 1, max_steps: 5, hub_penalty: 0.12, alternatives: 3 }, periods: [] };
}

test("connect prefers supported paths, never steps through broad terms, and falls back to weak links", () => {
  const strong = (a: number, b: number, n = 3): Atlas["edges"][number] => [a, b, n, 1, 1, ["p"], []];
  const g = new AtlasGraph(atlas([strong(0, 1), strong(1, 2), strong(0, 4, 9), strong(4, 2, 9)], ["hub"]));
  const paths = connect(g, { kind: "mark", id: "a" }, { kind: "mark", id: "c" });
  assert.deepEqual(paths[0].nodes, ["a", "b", "c"]);
  assert.ok(paths.every((p) => !p.nodes.includes("hub")));
  const weak = new AtlasGraph(atlas([[0, 3, 1, 0.5, 1, ["p"], []]]));
  const found = connect(weak, { kind: "mark", id: "a" }, { kind: "mark", id: "d" });
  assert.ok(found.length === 1 && found[0].lenient);
  assert.equal(weight({ a: 0, b: 1, n: 2, pmi: 0.5, episodes: 1, evidence: [], stated: [["a", "x", []]] }), 3);
});

test("labels never cover each other; dots on a line never overlap", () => {
  const box = (x: number) => ({ x0: x, x1: x + 10, y0: 0, y1: 10 });
  assert.deepEqual([...freeLabels([0, 5, 12], box)], [0, 12]);
  const placed = swarm([{ x: 0, r: 5 }, { x: 1, r: 5 }, { x: 2, r: 5 }]);
  for (const a of placed) for (const b of placed) if (a !== b) assert.ok(Math.hypot(a.x - b.x, a.dy - b.dy) >= a.r + b.r);
});

test("axis range leaves a far outlier out and keeps a close end", async () => {
  const { axisRange } = await import("./discover/centuries.ts");
  assert.deepEqual(axisRange([-3539, -583, -500, 1200, 1250, 1300]), [-583, 1300]);
  assert.deepEqual(axisRange([-583, -500, 1200, 1250, 1300]), [-583, 1300]);
});

test("a person's arcs leave out the weak pairs, as normal exploration does", async () => {
  const { partners, weakPairs } = await import("./discover/centuries.ts");
  const co = (id: string, source: string, target: string, evidence: string[], gaps: number[] | undefined) =>
    ({ id, kind: "co_discussed", source, target, count: evidence.length, pmi: 1, evidence, gaps }) as Edge;
  const edges = [co("c1", "a", "b", ["p1"], [3]), co("c2", "a", "c", ["p1"], [0]), co("c3", "a", "d", ["p1", "p2"], [4, 5]), co("c4", "e", "a", ["p1"], undefined)];
  const weak = weakPairs(edges, () => "e1");
  // One passage several sentences apart is weak; one sentence, two passages or no gaps at all are not.
  assert.deepEqual([...weak], ["a|b"]);
  const data = { people: [], said: [], undated: 0, settings: { min_shared_passages: 1, against: [] },
    together: [{ a: "a", b: "b", n: 1, pmi: 1, evidence: [] }, { a: "a", b: "c", n: 1, pmi: 1, evidence: [] }] } as unknown as Centuries;
  assert.deepEqual(partners(data, "a", weak).map((x) => x.other), ["c"]);
  assert.deepEqual(partners(data, "a").map((x) => x.other).sort(), ["b", "c"], "without the set, every pair");
});

test("readable threshold is the smallest that leaves few pairs", async () => {
  const { readableThreshold } = await import("./discover/centuries.ts");
  assert.equal(readableThreshold([1, 1, 1, 2, 2, 5], 3), 2);
  assert.equal(readableThreshold([1, 1], 3), 1);
});

test("label rows never overlap", async () => {
  const { labelRows } = await import("./discover/centuries.ts");
  const items = [0, 10, 20, 30, 45, 200].map((x) => ({ x }));
  const rows = labelRows(items, (i) => i.x, () => 40, 3);
  assert.deepEqual(rows.get(items[0]), { row: 0, anchor: "middle" });
  assert.deepEqual(rows.get(items[5]), { row: 0, anchor: "middle" });
  const span = (x: number, a: string) => (a === "middle" ? [x - 23, x + 23] : a === "start" ? [x - 6, x + 43] : [x - 43, x + 6]);
  const placed = [...rows].map(([i, p]) => { const [a, b] = span(i.x, p.anchor); return { a, b, x: i.x, r: p.row }; });
  assert.ok(placed.length > 2);
  for (const p of placed) for (const q of placed) {
    if (p !== q && p.r === q.r) assert.ok(p.b <= q.a || p.a >= q.b, "names overlap");
  }
});

test("label rows keep leaders clear while there is room", async () => {
  const { labelRows } = await import("./discover/centuries.ts");
  const items = [0, 100, 200].map((x) => ({ x }));
  const rows = labelRows(items, (i) => i.x, () => 40, 3);
  assert.deepEqual([...rows.values()].map((p) => p.row), [0, 0, 0]);
});

test("a period test is judged by its q-values when the data has them", async () => {
  const { outcome } = await import("./discover/time.ts");
  const base = { a: 0, b: 1, sentences_a: 9, sentences_b: 9, distance: 0.1, shared_episodes: 0 };
  // Significant alone, not after adjusting for the many tests.
  assert.equal(outcome({ ...base, p: 0.01, control: 0.01, q: 0.2, control_q: 0.01 }), "same");
  assert.equal(outcome({ ...base, p: 0.01, control: 0.01, q: 0.01, control_q: 0.3 }), "general");
  assert.equal(outcome({ ...base, p: 0.01, control: null, q: 0.01, control_q: null }), "differs");
  assert.equal(outcome({ ...base, p: 0.01, control: 0.01 }), "beyond", "older data: the p-values");
});

test("only the views the capability manifest allows are offered, all without a manifest", async () => {
  const { LENSES, offered, withheld } = await import("./discover/data.ts");
  assert.deepEqual(offered(null), LENSES);
  assert.deepEqual(withheld(null), []);
  const caps = { version: "capabilities/1", features: {},
    views: { atlas: { available: false, reason: "too few concepts for a map" }, centuries: { available: true },
             genealogy: { available: true }, fingerprints: { available: true }, "concepts-in-time": { available: true } } };
  assert.deepEqual(offered(caps).map((l) => l.id), ["centuries", "genealogy", "fingerprints", "time"]);
  assert.deepEqual(withheld(caps).map((l) => [l.id, l.reason]),
    [["atlas", "too few concepts for a map"], ["table", "not computed for this export"]]);
});

test("an area with nothing to compare with sits on the baseline", async () => {
  const { score } = await import("./discover/fingerprints.ts");
  const area = { archive: null, episodes: 0.5, weight: 1, passages: 3, concepts: [], evidence: [] };
  assert.equal(score(area, "archive"), 0);
  assert.equal(score(area, "episodes"), 0.5);
});

test("a view keeps the app's name unless the archive names it", async () => {
  const { LENSES, lensLabel } = await import("./discover/data.ts");
  const table = LENSES.find((l) => l.id === "table")!;
  assert.equal(lensLabel(table), "Philosophers' Table");
  assert.equal(lensLabel(table, { table: "Guests' Table" }), "Guests' Table");
  assert.equal(lensLabel(LENSES[0], { table: "Guests' Table" }), LENSES[0].label);
});
