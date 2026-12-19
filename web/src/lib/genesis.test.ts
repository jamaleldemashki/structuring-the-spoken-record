import { test } from "node:test";
import assert from "node:assert/strict";
import { chooseScene, chooseSeeds, unit } from "./genesis.ts";
import type { Edge, Entity, Passage } from "./types.ts";

const rel = (a: string, b: string) => ({ id: `r-${a}-${b}`, kind: "relation", source: a, target: b, predicate: "p", label: "p", status: "nli_supported", confidence: 1, evidence: [] }) as unknown as Edge;
const co = (a: string, b: string) => ({ id: `${a}~${b}`, kind: "co_discussed", source: a, target: b, count: 1, pmi: 0, evidence: [], score: 1, weight: 0 }) as unknown as Edge;

// Two groups: a, b, c, d linked among themselves; x, y apart. "Dans ce passage" checks another language.
const text = "Dans ce passage, Alpha parle avec Beta de la lumière, puis Gamma répond à Delta longuement.";
const passages = new Map<string, Passage>([["p1", { id: "p1", episode_id: "e", index: 0, start_s: 0, end_s: 1, word_count: 15, text }]]);
const at = (word: string) => ({ passage_id: "p1", start: text.indexOf(word), end: text.indexOf(word) + word.length });
const ent = (id: string, label: string, word: string, extra: Partial<Entity> = {}) =>
  ({ id, label, type: "person", qid: null, mention_count: 1, episode_ids: ["e"], occurrences: [at(word)], ...extra }) as unknown as Entity;
const entities = new Map<string, Entity>([
  ["a", ent("a", "Alpha the Elder", "Alpha", { image: { thumb: "a.jpg" } as Entity["image"] })], ["b", ent("b", "Beta", "Beta")],
  ["c", ent("c", "Gamma", "Gamma")], ["d", ent("d", "Delta", "Delta")], ["x", ent("x", "X", "lumière")], ["y", ent("y", "Y", "longuement", { generic: true })],
]);
const links = [rel("a", "b"), co("a", "c"), co("b", "c"), co("c", "d"), co("x", "y")];
const scene = (l = links) => chooseScene(l, (id) => entities.get(id), (id) => passages.get(id), () => true);

test("the hash is stable and spreads keys that differ only at the end", () => {
  assert.equal(unit("abc"), unit("abc"));
  const xs = ["k1x", "k2x", "k3x", "k4x", "k5x", "k6x"].map(unit);
  assert.ok(Math.max(...xs) - Math.min(...xs) > 0.4, "not bunched");
  assert.ok(xs.every((v) => v >= 0 && v < 1));
});

test("the topics are one connected group out of the map's own links, the most linked first", () => {
  const seeds = chooseSeeds(links, () => true, 4);
  assert.deepEqual(new Set(seeds), new Set(["a", "b", "c", "d"]));
  assert.ok(seeds[0] === "c" || seeds[0] === "a", "starts with the most linked");
  assert.deepEqual(chooseSeeds(links, () => true, 4), seeds, "deterministic");
  assert.deepEqual(chooseSeeds([...links].reverse(), () => true, 4).sort(), [...seeds].sort(), "independent of order");
  assert.deepEqual(chooseSeeds([], () => true), []);
});

test("only links the map draws are shown, named relations first, and generic topics are left out", () => {
  const s = scene();
  const ids = s.seeds.map((x) => x.id);
  assert.ok(!ids.includes("y"));
  for (const l of s.links) {
    const [p, q] = [ids[l.a], ids[l.b]];
    assert.ok(links.some((ed) => (ed.source === p && ed.target === q) || (ed.source === q && ed.target === p)), `${p}-${q} is a drawn link`);
  }
  assert.equal(s.links[0].relation, true);
});

test("every word is cut from a transcript, and a topic's own word from where it was said", () => {
  const s = scene();
  for (const w of s.words) assert.ok(text.includes(w.text), `"${w.text}" comes from the passage`);
  const alpha = s.seeds.find((x) => x.id === "a")!;
  assert.deepEqual(alpha.spoken, ["Alpha"], "the spoken form, not the label");
  assert.equal(alpha.image, "a.jpg");
  assert.equal(s.seeds.find((x) => x.id === "b")!.image, null, "no portrait: drawn as its type");
  assert.ok(s.words.some((w) => w.seed !== null) && s.words.some((w) => w.seed === null));
  assert.deepEqual(scene(), s, "the same scene every time");
});

test("a topic without transcript text still gets its name, and an empty map gives an empty scene", () => {
  const silent = new Map(entities); silent.set("d", ent("d", "Delta", "Delta", { occurrences: [] }));
  const s = chooseScene(links, (id) => silent.get(id), (id) => passages.get(id), () => true);
  assert.deepEqual(s.seeds.find((x) => x.id === "d")?.spoken, ["Delta"]);
  assert.deepEqual(scene([]), { seeds: [], links: [], words: [] });
});

test("the scene starts from what the way in asked for, as far as the map draws it", () => {
  // An exploration of d: d first, then its neighbourhood.
  const fromD = chooseSeeds(links, () => true, 3, ["d"]);
  assert.equal(fromD[0], "d");
  assert.ok(fromD.includes("c"), "grows from d along the map's links");
  // A connection: its steps in order, cut to the number of topics.
  assert.deepEqual(chooseSeeds(links, () => true, 2, ["a", "c", "d"]), ["a", "c"]);
  // Something the map does not draw is passed over.
  assert.equal(chooseSeeds(links, (id) => id !== "d", 3, ["d"])[0], chooseSeeds(links, (id) => id !== "d", 3)[0]);
  // A generic topic is shown when it was asked for, and only then.
  const asked = chooseScene(links, (id) => entities.get(id), (id) => passages.get(id), () => true, undefined, ["y"]);
  assert.equal(asked.seeds[0].id, "y");
  assert.ok(!scene().seeds.some((x) => x.id === "y"));
});
