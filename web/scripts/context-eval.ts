// What the map draws with and without the weak "discussed together" pairs, measured with the app's
// own code (filters.ts, episodes.ts, strength.ts) on real data. Read-only.
//
//   node scripts/context-eval.ts [data folder] [--json out.json]
//
// 1. The default map ("Most discussed", 150 topics) at every step, weak pairs left out (the default)
//    and included (the selection before the rule): links by kind, connected topics and concepts.
// 2. Representative detail levels (0, 10, 20, 30, 50, 75 and 100%, at the nearest slider step) for
//    that scope and for every topic: links drawn by kind and class, connected topics and concepts,
//    density, and how long choosing the links takes (median of five runs).
// 3. One topic's own level (applyShares) for the most named topics: partners shown at each step,
//    which must only grow.
// 4. Filters: every episode alone, how many of its pairs are weak inside it, and how many topics
//    keep a link at the middle level; and which "view on" anchor a concept gets inside one episode
//    when the passages and mentions are counted inside the filters, against the whole archive.
import { readFileSync, writeFileSync } from "node:fs";
import { buildIndex } from "../src/lib/data.ts";
import { configureTypes } from "../src/lib/entityStyle.ts";
import { episodeLinks } from "../src/lib/episodes.ts";
import { defaultFilters, linksInView, mentionsInView, visiblePassages, type Filters } from "../src/lib/filters.ts";
import { anchors, applyShares, drawnLinks, isView, rankPartners, shownOf, stepOf } from "../src/lib/strength.ts";
import type { CoEdge, Dataset, Edge, RelationEdge } from "../src/lib/types.ts";

const args = process.argv.slice(2);
const folder = args.find((a, i) => !a.startsWith("--") && !args[i - 1]?.startsWith("--")) ?? "public/data";
const jsonOut = args.includes("--json") ? args[args.indexOf("--json") + 1] : null;
const DETAIL_SIZE_MAIN = 150;

function load(name: string): unknown {
  const value = JSON.parse(readFileSync(`${folder}/${name}.json`, "utf8"));
  return Array.isArray(value?.split_parts) ? value.split_parts.flatMap((p: string) => JSON.parse(readFileSync(`${folder}/${p}`, "utf8"))) : value;
}
const ds = Object.fromEntries(["site", "episodes", "passages", "entities", "edges", "related", "summary"].map((n) => [n, load(n)])) as unknown as Dataset;
configureTypes(ds.site);
const idx = buildIndex(ds);
const type = (id: string) => idx.entity.get(id)!.type;
const median = (xs: number[]) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)];
function timed<T>(f: () => T, runs = 5): [T, number] {
  let out!: T;
  const ms: number[] = [];
  for (let i = 0; i < runs; i++) { const t = performance.now(); out = f(); ms.push(performance.now() - t); }
  return [out, Math.round(median(ms) * 10) / 10];
}

function scopeOf(f: Filters, vp: Set<string>): Set<string> {
  const passages = new Map<string, number>();
  for (const l of episodeLinks(ds, idx, vp, f)) passages.set(l.source, (passages.get(l.source) ?? 0) + l.count);
  return new Set([...passages].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, DETAIL_SIZE_MAIN).map(([id]) => id));
}

function measure(drawn: Edge[], nodes: Set<string>) {
  const connected = new Set(drawn.flatMap((e) => [e.source, e.target]));
  const relations = drawn.filter((e): e is RelationEdge => e.kind === "relation");
  const co = drawn.filter((e): e is CoEdge => e.kind === "co_discussed");
  const classes: Record<string, number> = {};
  for (const e of co) classes[e.evidenceClass ?? "none"] = (classes[e.evidenceClass ?? "none"] ?? 0) + 1;
  const concepts = [...nodes].filter((id) => type(id) === "Concept");
  return { links: drawn.length, specific: relations.filter((e) => !isView(e)).length, view_on: relations.filter(isView).length,
    anchors: relations.filter((e) => e.anchor).length, co_discussed: co.length, classes,
    connected_topics: connected.size, topics: nodes.size, connected_concepts: concepts.filter((id) => connected.has(id)).length,
    concepts: concepts.length, density: Number((2 * drawn.length / (nodes.size * (nodes.size - 1))).toFixed(6)) };
}

const report: Record<string, unknown> = { folder, policy: ds.site.contextual ?? null };
const base = defaultFilters(ds);
const vp = visiblePassages(ds, idx, base);
const mentions = mentionsInView(idx, vp);

// 1 and 2.
const LEVELS = [0, 0.1, 0.2, 0.3, 0.5, 0.75, 1].map((l) => ({ asked: l, step: stepOf(l) / 100 }));
for (const weak of [false, true]) {
  const f = { ...base, weak };
  const [all, viewMs] = timed(() => linksInView(ds, idx, vp, f));
  const scope = scopeOf(f, vp);
  const inScope = all.filter((e) => scope.has(e.source) && scope.has(e.target));
  const everyone = new Set(all.flatMap((e) => [e.source, e.target]));
  const steps = [];
  for (let s = 0; s <= 10; s++) steps.push({ step: s, ...measure(drawnLinks(inScope, s / 10, mentions), scope) });
  const levels = LEVELS.map(({ asked, step }) => {
    const [main, mainMs] = timed(() => drawnLinks(inScope, step, mentions));
    const [whole, wholeMs] = timed(() => drawnLinks(all, step, mentions), 3);
    return { asked, step, main: { ...measure(main, scope), ms: mainMs }, whole: { ...measure(whole, everyone), ms: wholeMs } };
  });
  report[weak ? "weak_included" : "weak_left_out"] = { links_in_view: all.length,
    co_in_view: all.filter((e) => e.kind === "co_discussed").length, links_in_view_ms: viewMs, steps, levels };
}

// 3. One topic's own level, for the 20 most named topics with links.
{
  const f = { ...base };
  const all = linksInView(ds, idx, vp, f);
  const ranked = rankPartners(all, mentions);
  const top = [...ranked.keys()].sort((a, b) => idx.entity.get(b)!.mention_count - idx.entity.get(a)!.mention_count).slice(0, 20);
  const base0 = drawnLinks(all, 0, mentions);
  const rows = top.map((id) => {
    const shown = [];
    let monotonic = true, prev = new Set<string>();
    for (let s = 0; s <= 10; s++) {
      const drawn = applyShares(base0, ranked, new Map([[id, s / 10]]));
      const mine = new Set(drawn.filter((e) => e.source === id || e.target === id).map((e) => e.id));
      if ([...prev].some((x) => !mine.has(x))) monotonic = false;
      prev = mine;
      shown.push(shownOf(ranked.get(id)!, s / 10));
    }
    return { id, label: idx.entity.get(id)!.label, partners: ranked.get(id)!.length, shown, monotonic };
  });
  report.topic_levels = rows;
}

// 4. Filters: each episode alone.
{
  const rows = [];
  for (const ep of ds.episodes) {
    const f = { ...base, only: new Set([ep.id]) };
    const v = visiblePassages(ds, idx, f);
    const withWeak = linksInView(ds, idx, v, { ...f, weak: true });
    const co = withWeak.filter((e): e is CoEdge => e.kind === "co_discussed");
    const without = withWeak.filter((e) => e.kind !== "co_discussed" || (e as CoEdge).evidenceClass !== "weak");
    const m = mentionsInView(idx, v);
    const topics = new Set(withWeak.flatMap((e) => [e.source, e.target]));
    const kept = (links: Edge[], level: number) => new Set(drawnLinks(links, level, m).flatMap((e) => [e.source, e.target])).size;
    rows.push({ episode: ep.code, topics: topics.size, co: co.length, weak: co.filter((e) => e.evidenceClass === "weak").length,
      connected_step_5_with_weak: kept(withWeak, 0.5), connected_step_5: kept(without, 0.5),
      connected_step_0: kept(without, 0) });
  }
  const sum = (k: keyof typeof rows[number]) => rows.reduce((n, r) => n + (r[k] as number), 0);
  report.episodes_alone = { episodes: rows.length, co: sum("co"), weak: sum("weak"),
    median_weak_share: median(rows.map((r) => r.weak / Math.max(1, r.co))),
    topics: sum("topics"), connected_step_5_with_weak: sum("connected_step_5_with_weak"), connected_step_5: sum("connected_step_5"),
    connected_step_0: sum("connected_step_0") };

  // Anchors inside one episode: the passages of each "view on" and the mentions counted inside the
  // filters (the app), against counts from the whole archive (before).
  let differ = 0, total = 0;
  const examples: unknown[] = [];
  for (const ep of ds.episodes) {
    const f = { ...base, only: new Set([ep.id]) };
    const v = visiblePassages(ds, idx, f);
    const links = linksInView(ds, idx, v, f);
    const now = anchors(links, mentionsInView(idx, v));
    const before = anchors(links.map((e) => (e.kind === "relation" ? { ...e, count: undefined } : e)), (id) => idx.entity.get(id)?.mention_count ?? 0);
    const partner = (eds: Edge[]) => new Map(eds.map((e) => [e.target, e.source]));
    const a = partner(now), b = partner(before);
    for (const [topic, who] of a) {
      total++;
      if (b.get(topic) !== who) {
        differ++;
        if (examples.length < 12) {
          const count = (s: string) => (links.find((e) => e.kind === "relation" && isView(e) && e.source === s && e.target === topic) as RelationEdge | undefined);
          const label = (x: string | undefined) => (x ? idx.entity.get(x)!.label : null);
          examples.push({ episode: ep.code, topic: label(topic), now: label(who), now_passages_in_view: count(who)?.count,
            before: label(b.get(topic)), before_passages_in_view: count(b.get(topic)!)?.count,
            before_passages_in_archive: count(b.get(topic)!)?.evidence.length });
        }
      }
    }
  }
  report.anchors_inside_one_episode = { anchors: total, differ, examples };
}

const w = report as { weak_left_out: { steps: ReturnType<typeof measure>[]; levels: unknown[] }; weak_included: { steps: ReturnType<typeof measure>[] } };
console.log("| step | links (weak left out) | of them discussed together | connected topics | concepts | links (weak included) | discussed together | connected topics | concepts |");
console.log("|---:|---:|---:|---:|---:|---:|---:|---:|---:|");
w.weak_left_out.steps.forEach((r, i) => {
  const o = w.weak_included.steps[i];
  console.log(`| ${i} | ${r.links} | ${r.co_discussed} | ${r.connected_topics} | ${r.connected_concepts} of ${r.concepts} | ${o.links} | ${o.co_discussed} | ${o.connected_topics} | ${o.connected_concepts} of ${o.concepts} |`);
});
console.log(JSON.stringify({ levels: (report.weak_left_out as { levels: unknown }).levels }, null, 0).slice(0, 4000));
console.log(JSON.stringify({ included_levels: (report.weak_included as { levels: unknown }).levels }, null, 0).slice(0, 4000));
console.log(JSON.stringify({ topic_levels: report.topic_levels }).slice(0, 2500));
console.log(JSON.stringify({ episodes_alone: report.episodes_alone, anchors: report.anchors_inside_one_episode }, null, 1));
if (jsonOut) writeFileSync(jsonOut, JSON.stringify(report, null, 1) + "\n");
