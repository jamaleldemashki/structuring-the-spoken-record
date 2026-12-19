import { test } from "node:test";
import assert from "node:assert/strict";
import { arrange, lineWidth, placeAt, stanceCounts, tiesAmong } from "./discover/table.ts";
import type { TableConcept, TableSeat } from "./discover/data.ts";
import type { Edge } from "./types.ts";

const seat = (id: string, stance: TableSeat["stance"] = "undetermined", passages = 3): TableSeat =>
  ({ id, passages, episodes: 1, stance, stated: [], evidence: [] });
const concept = (n: number, guests = 0): TableConcept => ({ id: "c", passages: 40, candidates: n + guests, positions: 0,
  seats: Array.from({ length: n }, (_, i) => seat(`t${i}`)), guests: Array.from({ length: guests }, (_, i) => seat(`g${i}`)) });

test("the table has its seats, empty places when fewer thinkers qualify, and the free place last", () => {
  const places = arrange(concept(7, 2), 10, null);
  assert.equal(places.length, 11);
  assert.deepEqual(places.map((p) => p.kind), [...Array(7).fill("thinker"), "empty", "empty", "empty", "free"]);
  const g = concept(10, 2);
  const withGuest = arrange(g, 10, g.guests[1]);
  assert.deepEqual(withGuest[10], { kind: "thinker", seat: g.guests[1], guest: true });
});

test("places go clockwise from the top", () => {
  const first = placeAt(0, 11), quarter = placeAt(11 / 4, 11);
  assert.ok(Math.abs(first.x) < 1e-9 && first.y === -1);
  assert.ok(quarter.x > 0.99, "a quarter round is on the right");
});

test("stances are counted for every kind, none missing", () => {
  const counts = stanceCounts([seat("a", "critical"), seat("b", "critical"), seat("c", "unspecified")]);
  assert.deepEqual([...counts], [["supportive", 0], ["critical", 2], ["mixed", 0], ["introduced", 0], ["unspecified", 1], ["undetermined", 0]]);
});

test("a table exported before 2026-12 is read in the current words, and the legend has only what the settings can give", async () => {
  const { currentStances, stancesOf } = await import("./discover/table.ts");
  const old = { default: "c", eligible: 3, stances: ["supportive", "critical", "mixed", "neutral", "undetermined"],
    settings: { seats: 10, min_shared_passages: 2, supportive: ["introduced"], critical: ["rejected"], neutral: ["view_on"],
      require_link: true, require_lifetime: true, exclude_living: true, statuses: ["nli_supported"], min_concept_passages: 10 },
    concepts: [{ id: "c", passages: 9, candidates: 4, positions: 3, guests: [],
      seats: [seat("a", "supportive" as never), seat("b", "neutral" as never), seat("d", "mixed" as never), seat("e", "undetermined")] }] };
  const now = currentStances(old as never);
  assert.deepEqual(now.concepts[0].seats.map((s) => s.stance), ["introduced", "unspecified", "critical", "undetermined"]);
  assert.deepEqual(now.stances, ["critical", "introduced", "unspecified", "undetermined"]);
  assert.deepEqual(stancesOf(now.settings), now.stances);
  // Current data is left as it is.
  assert.equal(currentStances(now), now);
});

test("line width grows with passages but the most discussed does not drown the rest", () => {
  assert.equal(lineWidth(100, 100), 5);
  assert.ok(lineWidth(25, 100) === 3 && lineWidth(0, 100) === 1);
});

test("ties are the verified relations between thinkers at the table, each once", () => {
  const rel = (id: string, source: string, target: string, predicate: string, status: "nli_supported" | "unverified" = "nli_supported") =>
    ({ id, kind: "relation", source, target, predicate, label: predicate, status, confidence: 1, evidence: ["p"] }) as Edge;
  const edges = [rel("1", "a", "b", "criticized"), rel("2", "b", "c", "influenced_by"), rel("3", "a", "x", "criticized"),
    rel("4", "a", "c", "rejected", "unverified")];
  const edgesOf = new Map<string, Edge[]>();
  for (const e of edges) for (const id of [e.source, e.target]) edgesOf.set(id, [...(edgesOf.get(id) ?? []), e]);
  const ties = tiesAmong(["a", "b", "c"], edgesOf, ["nli_supported"], ["criticized", "rejected"]);
  assert.deepEqual(ties.map((t) => [t.a, t.b, t.against]), [["a", "b", true], ["b", "c", false]]);
});
