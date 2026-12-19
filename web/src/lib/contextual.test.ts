// Which "discussed together" pairs normal exploration may draw, and in which order (strength.ts,
// the same rules as the pipeline's contextual.py). Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildIndex } from "./data.ts";
import { configureTypes } from "./entityStyle.ts";
import { activeFilterCount, defaultFilters, linksInView, mentionsInView, visiblePassages } from "./filters.ts";
import { replay, sceneEdges } from "./scene.ts";
import { anchors, applyShares, coOrder, contextOf, DEFAULT_CONTEXTUAL, drawnLinks, qualify, rankPartners, weighted } from "./strength.ts";
import type { CoEdge, Dataset, Edge, Entity, Site } from "./types.ts";

const site: Site = {
  schema_version: 2, archive_id: "test", title: "Test", subtitle: "", series_label: null, era_label: null,
  entity_types: [{ type: "Person", label: "Person", plural: "people", visible_by_default: true },
    { type: "Concept", label: "Concept", plural: "concepts", visible_by_default: true }],
  lifespan_type: null, lived_presets: [], search_placeholder: "Search",
};
configureTypes(site);

const episodeOf = (p: string) => ({ p1: "e1", p2: "e1", p3: "e2", p4: "e3" } as Record<string, string>)[p];
const co = (id: string, source: string, target: string, evidence: string[], gaps?: (number | null)[]): CoEdge =>
  ({ id, kind: "co_discussed", source, target, count: evidence.length, pmi: 0, evidence, ...(gaps ? { gaps } : {}) });
const rel = (id: string, source: string, target: string, predicate: string, evidence: string[]): Edge =>
  ({ id, kind: "relation", source, target, predicate, label: predicate, status: "nli_supported", confidence: 0.9, evidence });
const kind = (ed: CoEdge, visible?: Set<string>) => contextOf(ed, episodeOf, visible).evidenceClass;

test("a pair is close, adjacent, repeated or weak by its evidence, with the pipeline's rules", () => {
  assert.equal(kind(co("a", "x", "y", ["p1"], [0])), "close");
  assert.equal(kind(co("a", "x", "y", ["p1"], [1])), "adjacent");
  assert.equal(kind(co("a", "x", "y", ["p1"], [2])), "weak");
  assert.equal(kind(co("a", "x", "y", ["p1", "p2"], [2, 2])), "repeated", "two passages of one episode");
  const across = contextOf(co("a", "x", "y", ["p1", "p3", "p4"], [2, 2, 1]), episodeOf);
  assert.equal(across.evidenceClass, "adjacent", "the closest passage decides");
  assert.deepEqual([across.count, across.same, across.adjacent, across.far, across.episodes], [3, 0, 1, 2, 3]);
  // The same passage twice is one passage, at its closest gap.
  const twice = contextOf(co("a", "x", "y", ["p1", "p1"], [2, 0]), episodeOf);
  assert.deepEqual([twice.count, twice.same, twice.evidenceClass], [1, 1, "close"]);
  assert.equal(kind(co("a", "x", "y", ["p1", "p1"], [2, 2])), "weak");
  assert.equal(qualify({ count: 1, gap: 1 }, { ...DEFAULT_CONTEXTUAL, near_gap: 0 }), "weak", "near can mean one sentence only");
  assert.equal(qualify({ count: 2, gap: 2 }, { ...DEFAULT_CONTEXTUAL, repeated_passages: 3 }), "weak");
});

test("missing sentence gaps are not taken for distance", () => {
  assert.equal(kind(co("a", "x", "y", ["p1"])), "unknown", "an export from before the gaps");
  assert.equal(kind(co("a", "x", "y", ["p1", "p3"])), "repeated");
  assert.equal(kind(co("a", "x", "y", ["p1"], [null])), "unknown", "a passage without sentence boundaries");
  assert.equal(kind(co("a", "x", "y", ["p1", "p1"], [null, 1])), "adjacent");
  assert.equal(contextOf(co("a", "x", "y", ["p1"], [2]), episodeOf, new Set()).count, 0, "no evidence in view");
});

test("the evidence is counted inside the filters: repeated in the archive can be weak in one episode", () => {
  const ed = co("a", "x", "y", ["p1", "p3"], [2, 2]);
  assert.equal(kind(ed), "repeated");
  const [inside] = weighted([ed], new Set(["p1", "p2"]), new Map(), undefined, episodeOf);
  assert.deepEqual([inside.count, inside.episodesInView, inside.evidenceClass], [1, 1, "weak"]);
  assert.equal(weighted([ed], new Set(["p2"]), new Map(), undefined, episodeOf).length, 0, "no passage in view, no link");
});

test("close pairs come first, then adjacent, then repeated, and weak ones last when they are included", () => {
  const f = new Map([["x", new Set(["p1", "p2", "p3", "p4"])], ...["a", "b", "c", "d"].map((id) => [id, new Set(["p1", "p2", "p3", "p4"])] as const)]);
  const all = new Set(["p1", "p2", "p3", "p4"]);
  const links = weighted([co("w", "x", "d", ["p4"], [2]), co("r", "x", "c", ["p1", "p3"], [2, 2]), co("n", "x", "b", ["p1", "p2", "p3"], [1, 1, 1]),
    co("s", "x", "a", ["p1"], [0])], all, new Map(), f, episodeOf);
  assert.deepEqual([...links].sort(coOrder).map((e) => e.id), ["s", "n", "r", "w"]);
  // Inside one closeness the score decides: a partner mostly named with x beats one named everywhere.
  const g = new Map([["x", new Set(["p1", "p2"])], ["rare", new Set(["p1", "p2"])], ["hub", new Set(["p1", "p2", "p3", "p4"])]]);
  const two = weighted([co("h", "x", "hub", ["p1", "p2"], [0, 2]), co("q", "x", "rare", ["p1", "p2"], [2, 0])], all, new Map(), g, episodeOf);
  assert.deepEqual([...two].sort(coOrder).map((e) => e.id), ["q", "h"]);
  // Equal in everything: the id decides, so the order never depends on the input.
  const same = weighted([co("b2", "x", "b", ["p1"], [0]), co("a2", "x", "a", ["p1"], [0])], all, new Map(), undefined, episodeOf);
  assert.deepEqual([...same].sort(coOrder).map((e) => e.id), ["a2", "b2"]);
  assert.deepEqual([...same].reverse().sort(coOrder).map((e) => e.id), ["a2", "b2"]);
  // Without gaps (older data) repeated and unknown pairs share one tier, ordered by the score as before.
  const old = weighted([co("o1", "x", "a", ["p1"]), co("o2", "x", "b", ["p1", "p3"])], all, new Map(), f, episodeOf);
  old.forEach((e) => { e.score = e.id === "o1" ? 2 : 1; });
  assert.deepEqual([...old].sort(coOrder).map((e) => e.id), ["o1", "o2"]);
});

const ent = (id: string, type: string, passages: string[]): Entity => ({
  id, label: id, type, aliases: [], qid: null, link_status: "not_attempted", mention_count: passages.length, episode_ids: [],
  resolution_status: "provisional", occurrences: passages.map((p) => ({ passage_id: p, start: 0, end: 1 })) });

function dataset(contextual?: Site["contextual"]): Dataset {
  return {
    site: { ...site, ...(contextual ? { contextual } : {}) },
    episodes: ["e1", "e2", "e3"].map((id, i) => ({ id, code: `E ${i + 1}`, title: id, date: `202${i}-01-01`, series: null, era: null,
      audio_url: null, source_url: null, passage_count: 2 })),
    passages: ["p1", "p2", "p3", "p4"].map((id, i) => ({ id, episode_id: episodeOf(id)!, index: i, start_s: 0, end_s: 1, word_count: 3 })),
    entities: [ent("plato", "Person", ["p1", "p2", "p3", "p4", "p4"]), ent("soul", "Concept", ["p1", "p3"]), ent("lonely", "Person", ["p2"]),
      ent("forms", "Concept", ["p1", "p3", "p4"]), ent("aristotle", "Person", ["p1", "p3", "p4"]), ent("elsewhere", "Person", ["p4"])],
    edges: [
      rel("v1", "plato", "soul", "view_on", ["p1"]), rel("v2", "aristotle", "soul", "view_on", ["p3", "p4"]),
      rel("i1", "plato", "lonely", "influenced_by", ["p2"]),
      co("c-pl", "plato", "lonely", ["p2"], [2]),
      co("c-ps", "plato", "soul", ["p1", "p3"], [2, 2]),
      co("c-pf", "plato", "forms", ["p1", "p3", "p4"], [0, 2, 2]),
      co("c-pe", "plato", "elsewhere", ["p4"], [2]),
      co("c-ae", "aristotle", "elsewhere", ["p4"], [1]),
    ],
    related: [], summary: { episodes: 3, passages: 4, entities: 6, relation_edges: 3, co_discussed_edges: 5, related_passages: 0,
      relation_status: "nli_supported", discovery_method: null, lifespans: "not_enriched" },
  };
}

test("weak pairs are left out of every link the app draws from, unless the filters include them", () => {
  const ds = dataset(), idx = buildIndex(ds), f = defaultFilters(ds), vp = visiblePassages(ds, idx, f);
  assert.equal(f.weak, false);
  const links = linksInView(ds, idx, vp, f);
  const ids = links.map((e) => e.id).sort();
  assert.deepEqual(ids, ["c-ae", "c-pf", "c-ps", "i1", "v1", "v2"], "plato-elsewhere and plato-lonely are weak");
  // The named relation of a weak pair stays, with its evidence counted in view.
  const i1 = links.find((e) => e.id === "i1")!;
  assert.equal(i1.kind === "relation" && i1.count, 1);
  // An item whose only other pair is weak has no "discussed together" partner, wherever it is asked from.
  const ranked = rankPartners(links);
  assert.ok(!ranked.get("elsewhere")!.some((p) => p.id === "plato"));
  assert.ok(drawnLinks(links, 1).every((e) => e.id !== "c-pe"));
  assert.ok(applyShares(drawnLinks(links, 0), ranked, new Map([["plato", 1]])).every((e) => e.id !== "c-pe"));
  // Asked for, they come back everywhere, after the others, and the filter counts as changed.
  const weak = { ...f, weak: true };
  const all = linksInView(ds, idx, vp, weak);
  assert.ok(all.some((e) => e.id === "c-pe"));
  assert.ok(drawnLinks(all, 1).some((e) => e.id === "c-pe"));
  assert.ok(applyShares(drawnLinks(all, 0), rankPartners(all), new Map([["plato", 1]])).some((e) => e.id === "c-pe"));
  assert.equal(rankPartners(all).get("plato")!.at(-1)!.id, "elsewhere", "the weak partner ranks last");
  assert.equal(activeFilterCount(ds, weak), 1);
  // A pair with a named relation is drawn once, as the relation.
  assert.ok(drawnLinks(all, 1).every((e) => e.id !== "c-pl"));
});

test("a higher level only adds links within one rule, on the map and for one item", () => {
  const ds = dataset(), idx = buildIndex(ds), f = defaultFilters(ds);
  for (const weak of [false, true]) {
    const links = linksInView(ds, idx, visiblePassages(ds, idx, f), { ...f, weak });
    const ranked = rankPartners(links);
    let before = new Set<string>(), mine = new Set<string>();
    for (let s = 0; s <= 10; s++) {
      const now = new Set(drawnLinks(links, s / 10).map((e) => e.id));
      assert.ok([...before].every((id) => now.has(id)), `map, step ${s}`);
      const own = new Set(applyShares(drawnLinks(links, 0), ranked, new Map([["plato", s / 10]])).filter((e) => e.source === "plato" || e.target === "plato").map((e) => e.id));
      assert.ok([...mine].every((id) => own.has(id)), `plato, step ${s}`);
      before = now; mine = own;
    }
  }
});

test("the step 0 anchor is chosen from the evidence inside the filters", () => {
  // Over the archive Aristotle has the most "view on" passages for soul; in episode e1 only Plato has one.
  const ds = dataset(), idx = buildIndex(ds);
  const f = { ...defaultFilters(ds), only: new Set(["e1"]) }, vp = visiblePassages(ds, idx, f);
  const links = linksInView(ds, idx, vp, f);
  assert.deepEqual(anchors(links, mentionsInView(idx, vp)).map((e) => e.id), ["v1"]);
  // In e2 and e3 both have one passage or more; Aristotle has two.
  const g = { ...defaultFilters(ds), only: new Set(["e2", "e3"]) }, vq = visiblePassages(ds, idx, g);
  assert.deepEqual(anchors(linksInView(ds, idx, vq, g), mentionsInView(idx, vq)).map((e) => e.id), ["v2"]);
  // A tie in passages goes to the topic named more inside the filters, not in the whole archive:
  // in e2 Aristotle is named twice and Plato once, over the archive Plato more often.
  const t = dataset();
  const more = (e: Entity) => ({ ...e, occurrences: [...e.occurrences, { passage_id: "p3", start: 2, end: 3 }], mention_count: e.mention_count + 1 });
  t.entities = t.entities.map((e) => (e.id === "aristotle" || e.id === "lonely" ? more(e) : e));
  // Plato keeps a specific relation in e2, so only soul and Aristotle look for an anchor there.
  t.edges = t.edges.map((e) => (e.id === "v1" || e.id === "i1" ? { ...e, evidence: ["p3"] } : e));
  const ti = buildIndex(t), tie = { ...defaultFilters(t), only: new Set(["e2"]) }, vt = visiblePassages(t, ti, tie);
  const tied = linksInView(t, ti, vt, tie), m = mentionsInView(ti, vt);
  assert.deepEqual([m("plato"), m("aristotle")], [1, 2]);
  assert.deepEqual(anchors(tied, m).map((e) => e.id), ["v2"]);
  assert.deepEqual(anchors(tied, (id) => ti.entity.get(id)!.mention_count).map((e) => e.id).sort(), ["v1", "v2"], "the archive's counts chose Plato for soul");
  assert.equal(mentionsInView(idx, visiblePassages(ds, idx, defaultFilters(ds)))("plato"), 5, "every passage in view: the mention count");
});

test("an export without sentence gaps or a stated rule loses no pair", () => {
  const ds = dataset();
  ds.edges = ds.edges.map((e) => (e.kind === "co_discussed" ? { ...e, gaps: undefined } : e));
  const idx = buildIndex(ds), f = defaultFilters(ds);
  const links = linksInView(ds, idx, visiblePassages(ds, idx, f), f);
  assert.equal(links.filter((e) => e.kind === "co_discussed").length, 5);
  // A stated rule is read from the export, here one that opens with the weak pairs drawn.
  const open = dataset({ ...DEFAULT_CONTEXTUAL, include_weak: true });
  assert.equal(defaultFilters(open).weak, true);
});

test("an exploration replays on the qualified links, and again when weak pairs are included", () => {
  const ds = dataset(), idx = buildIndex(ds), f = defaultFilters(ds), vp = visiblePassages(ds, idx, f);
  for (const weak of [false, true]) {
    const links = linksInView(ds, idx, vp, { ...f, weak }), ranked = rankPartners(links);
    const scene = replay([{ kind: "start", id: "elsewhere", share: 1 }], { links, ranked, share: 0 });
    const shown = sceneEdges(scene, drawnLinks(links, 0), ranked).map((e) => e.id);
    assert.equal(shown.includes("c-pe"), weak);
    assert.ok(shown.includes("c-ae"), "the adjacent pair is always there");
  }
});
