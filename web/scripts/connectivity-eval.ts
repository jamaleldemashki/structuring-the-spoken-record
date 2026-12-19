// How connected the whole map is at each step of the detail slider, measured with the app's own code
// (filters.ts, episodes.ts, strength.ts) on real data with the default filters. Read-only.
//
//   node scripts/connectivity-eval.ts [data folder] [--json out.json]
//
// For the "Most discussed" scope (state.svelte.ts, DETAIL_SIZE.main) and each step it prints the
// links drawn by kind, the topics with at least one drawn link, the concepts among them, and the
// links drawn only to give a topic its one link (strength.ts, `anchors`).
import { readFileSync, writeFileSync } from "node:fs";
import { buildIndex } from "../src/lib/data.ts";
import { configureTypes } from "../src/lib/entityStyle.ts";
import { episodeLinks } from "../src/lib/episodes.ts";
import { defaultFilters, linksInView, visiblePassages } from "../src/lib/filters.ts";
import { drawnLinks, isView } from "../src/lib/strength.ts";
import type { Dataset } from "../src/lib/types.ts";

const args = process.argv.slice(2);
const folder = args.find((a, i) => !a.startsWith("--") && !args[i - 1]?.startsWith("--")) ?? "public/data";
const jsonOut = args.includes("--json") ? args[args.indexOf("--json") + 1] : null;
/** The map's "Most discussed" (state.svelte.ts, DETAIL_SIZE.main, which Node cannot import). */
const DETAIL_SIZE_MAIN = 150;

function load(name: string): unknown {
  const value = JSON.parse(readFileSync(`${folder}/${name}.json`, "utf8"));
  return Array.isArray(value?.split_parts) ? value.split_parts.flatMap((p: string) => JSON.parse(readFileSync(`${folder}/${p}`, "utf8"))) : value;
}
const ds = Object.fromEntries(["site", "episodes", "passages", "entities", "edges", "related", "summary"].map((n) => [n, load(n)])) as unknown as Dataset;
configureTypes(ds.site);
const idx = buildIndex(ds);
const filters = defaultFilters(ds);
const vp = visiblePassages(ds, idx, filters);
const all = linksInView(ds, idx, vp, filters);
// The map's scope, as state.svelte.ts `mapTopics` chooses it.
const passages = new Map<string, number>();
for (const l of episodeLinks(ds, idx, vp, filters)) passages.set(l.source, (passages.get(l.source) ?? 0) + l.count);
const scope = new Set([...passages].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, DETAIL_SIZE_MAIN).map(([id]) => id));
const inScope = all.filter((e) => scope.has(e.source) && scope.has(e.target));
const type = (id: string) => idx.entity.get(id)!.type;
const concepts = [...scope].filter((id) => type(id) === "Concept");

const rows = [];
for (let step = 0; step <= 10; step++) {
  const drawn = drawnLinks(inScope, step / 10, (id) => idx.entity.get(id)?.mention_count ?? 0);
  const connected = new Set(drawn.flatMap((e) => [e.source, e.target]));
  const relations = drawn.filter((e) => e.kind === "relation");
  rows.push({
    step, links: drawn.length, relations: relations.length,
    specific: relations.filter((e) => !isView(e)).length, view_on: relations.filter(isView).length,
    anchors: relations.filter((e) => e.kind === "relation" && e.anchor).length,
    co_discussed: drawn.length - relations.length,
    connected_topics: connected.size, concepts: concepts.length,
    connected_concepts: concepts.filter((id) => connected.has(id)).length,
  });
}
console.log(`scope: ${scope.size} topics (${concepts.length} concepts), ${inScope.length} links inside it`);
console.log("| step | links | relations | specific | view on | of them anchors | discussed together | connected topics | connected concepts |");
console.log("|---:|---:|---:|---:|---:|---:|---:|---:|---:|");
for (const r of rows)
  console.log(`| ${r.step} | ${r.links} | ${r.relations} | ${r.specific} | ${r.view_on} | ${r.anchors} | ${r.co_discussed} | ${r.connected_topics} | ${r.connected_concepts} of ${r.concepts} |`);
if (jsonOut) writeFileSync(jsonOut, JSON.stringify({ folder, scope: scope.size, rows }, null, 1) + "\n");
