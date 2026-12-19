import { test } from "node:test";
import assert from "node:assert/strict";
import { constellation } from "./constellation.ts";
import type { Dataset } from "./types.ts";

function entity(id: string, type: string, mention_count: number, generic = false) {
  return { id, label: id, type, aliases: [], qid: null, link_status: "nil", mention_count, episode_ids: [], resolution_status: "", occurrences: [], generic };
}

const ds = {
  entities: [entity("a", "Person", 50), entity("b", "Concept", 40), entity("c", "Person", 30), entity("d", "Place", 99),
             entity("e", "Concept", 20, true), entity("f", "Concept", 10)],
  edges: [
    { id: "r1", kind: "relation", source: "a", target: "c", predicate: "influenced_by", label: "influenced by" },
    { id: "r2", kind: "relation", source: "a", target: "d", predicate: "influenced_by", label: "influenced by" },
    { id: "c1", kind: "co_discussed", source: "a", target: "b", count: 5, pmi: 2, evidence: [] },
    { id: "c2", kind: "co_discussed", source: "b", target: "f", count: 1, pmi: 1, evidence: [] },
  ],
} as unknown as Dataset;

test("the sky holds the most discussed topics of the shown types, and only their links", () => {
  const { stars, threads } = constellation(ds, new Set(["Person", "Concept"]), 3);
  assert.deepEqual(stars.map((s) => s.id), ["a", "b", "c"]);  // no place, no general word, top three
  const named = threads.map((t) => `${stars[t.a].id}${t.relation ? ">" : "-"}${stars[t.b].id}`).sort();
  assert.deepEqual(named, ["a-b", "a>c"]);
  assert.ok(stars.every((s) => Number.isFinite(s.x) && Number.isFinite(s.y)));
});

test("the same archive gives the same sky", () => {
  const one = constellation(ds, new Set(["Person", "Concept"])), two = constellation(ds, new Set(["Person", "Concept"]));
  assert.deepEqual(one.stars.map((s) => [s.x, s.y]), two.stars.map((s) => [s.x, s.y]));
});
