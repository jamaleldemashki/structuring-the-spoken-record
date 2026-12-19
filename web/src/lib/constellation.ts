// The picture of the archive behind the home page: the most discussed topics, laid out once
// with the same kind of forces as the map, and drawn as a slowly turning sky.
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from "d3-force";
import type { Dataset } from "./types.ts";

export interface Star { id: string; label: string; type: string; count: number; x: number; y: number; r: number; image?: string; }
export interface Thread { a: number; b: number; relation: boolean; }

/** How many discussion links each topic keeps. More would turn the sky into a web. */
const THREADS_PER_STAR = 3;

export function starSize(count: number) { return 3 + Math.sqrt(count) * 1.5; }

// The layout takes about 150 ms, so it is worked out once per archive and reused each time the
// home page opens again.
const made = new WeakMap<Dataset, Map<string, { stars: Star[]; threads: Thread[] }>>();

export function constellation(ds: Dataset, types: Set<string>, size = 160): { stars: Star[]; threads: Thread[] } {
  const key = `${[...types].sort().join()}|${size}`;
  if (!made.has(ds)) made.set(ds, new Map());
  const known = made.get(ds)!.get(key);
  if (known) return known;
  const result = layOut(ds, types, size);
  made.get(ds)!.set(key, result);
  return result;
}

function layOut(ds: Dataset, types: Set<string>, size: number): { stars: Star[]; threads: Thread[] } {
  const chosen = ds.entities.filter((e) => types.has(e.type) && !e.generic)
    .sort((a, b) => b.mention_count - a.mention_count || a.id.localeCompare(b.id)).slice(0, size);
  const at = new Map(chosen.map((e, i) => [e.id, i]));
  const stars: Star[] = chosen.map((e) => ({ id: e.id, label: e.label, type: e.type, count: e.mention_count, x: 0, y: 0, r: starSize(e.mention_count), image: e.image?.thumb }));
  const threads: Thread[] = [];
  const co = new Map<number, { other: number; weight: number }[]>();
  const seen = new Set<string>();
  for (const edge of ds.edges) {
    const a = at.get(edge.source), b = at.get(edge.target);
    if (a === undefined || b === undefined || a === b) continue;
    if (edge.kind === "relation") {
      const key = `${a}>${b}`;
      if (!seen.has(key)) { seen.add(key); threads.push({ a, b, relation: true }); }
    } else {
      const weight = edge.count * Math.max(0.1, edge.pmi);
      for (const [from, to] of [[a, b], [b, a]]) {
        if (!co.has(from)) co.set(from, []);
        co.get(from)!.push({ other: to, weight });
      }
    }
  }
  for (const [from, list] of co) {
    for (const { other } of list.sort((p, q) => q.weight - p.weight).slice(0, THREADS_PER_STAR)) {
      const key = from < other ? `${from}-${other}` : `${other}-${from}`;
      if (!seen.has(key)) { seen.add(key); threads.push({ a: from, b: other, relation: false }); }
    }
  }
  const links = threads.map((t) => ({ source: t.a, target: t.b, relation: t.relation }));
  forceSimulation(stars as (Star & { index?: number })[])
    .force("link", forceLink(links).distance((l) => ((l as { relation: boolean }).relation ? 95 : 125)).strength(0.3))
    .force("charge", forceManyBody<Star>().strength((s) => -110 - s.r * 14))
    .force("collide", forceCollide<Star>((s) => s.r + 6))
    .force("x", forceX(0).strength(0.07)).force("y", forceY(0).strength(0.1))
    .stop().tick(300);
  return { stars, threads };
}

/** Where most stars are, leaving out the few loose ones far outside. */
export function spread(stars: Star[]) {
  const pick = (q: number, values: number[]) => values.slice().sort((a, b) => a - b)[Math.floor(q * (values.length - 1))];
  const xs = stars.map((s) => s.x), ys = stars.map((s) => s.y);
  return { x0: pick(0.04, xs), x1: pick(0.96, xs), y0: pick(0.04, ys), y1: pick(0.96, ys) };
}
