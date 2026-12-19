import type { Atlas, AtlasNode } from "./data.ts";

export interface Link { a: number; b: number; n: number; pmi: number; episodes: number; evidence: string[]; stated: [string, string, string[]][] }
export type LinkKind = "said" | "together" | "meaning";

/** The weight of a link: passages together times PMI, plus stated relations. The same as the bridges' default weighting. */
export const weight = (L: Link) => L.n * Math.max(0.1, L.pmi) + 2 * L.stated.length;

export class AtlasGraph {
  readonly index = new Map<string, number>();
  readonly adj: Map<number, Link>[];
  readonly data: Atlas;
  constructor(data: Atlas) {
    this.data = data;
    data.nodes.forEach((n, i) => this.index.set(n.id, i));
    this.adj = data.nodes.map(() => new Map());
    for (const [a, b, n, pmi, episodes, evidence, stated] of data.edges) {
      const L = { a, b, n, pmi, episodes, evidence, stated };
      this.adj[a].set(b, L); this.adj[b].set(a, L);
    }
  }
  node = (id: string): AtlasNode | undefined => this.data.nodes[this.index.get(id) ?? -1];
  link = (a: string, b: string) => this.adj[this.index.get(a) ?? -1]?.get(this.index.get(b) ?? -1);
  /** The map's likeness between two concepts, when one is among the other's nearest. */
  meaning(a: string, b: string): number | null {
    return this.node(a)?.near?.find((x) => x[0] === b)?.[1] ?? this.node(b)?.near?.find((x) => x[0] === a)?.[1] ?? null;
  }
  kinds(a: string, b: string): LinkKind[] {
    const L = this.link(a, b), k: LinkKind[] = [];
    if (L?.stated.length) k.push("said");
    if (L?.n) k.push("together");
    if (this.meaning(a, b) != null) k.push("meaning");
    return k;
  }
  /** What a bridge links to in its two main territories, strongest first. */
  sides(id: string, per = 6): [number, string[]][] {
    const n = this.node(id)!, i = this.index.get(id)!;
    return n.sides.slice(0, 2).map(([r]) => [r, [...this.adj[i].entries()].filter(([j]) => this.data.nodes[j].region === r && j !== i)
      .sort((a, b) => weight(b[1]) - weight(a[1])).slice(0, per).map(([j]) => this.data.nodes[j].id)]);
  }
  /** The members of an end of Connect: one mark, a territory, or a school with what is named with it twice. */
  members(end: End): Set<number> {
    if (end.kind === "mark") return new Set([this.index.get(end.id)!]);
    if (end.kind === "region") return new Set(this.data.nodes.flatMap((n, i) => (n.region === end.id ? [i] : [])));
    return new Set((this.data.groups.find((g) => g.id === end.id)?.members ?? [end.id]).map((id) => this.index.get(id)!).filter((i) => i != null));
  }
}

export type End = { kind: "mark"; id: string } | { kind: "region"; id: number } | { kind: "group"; id: string };
export interface Path { nodes: string[]; cost: number; weakest: number; said: number; regions: number[]; lenient: boolean }

/**
 * Paths between two ends through the podcast's links, best supported first (see ConnectConfig in
 * views_models.py): Dijkstra on 1 / weight with a cost for passing through hubs, broad terms never
 * steps, each next path avoiding the middle of the ones before; then ranked by the weakest step,
 * then by how many steps are said, then by length. When no strong path exists, weak links are allowed
 * and the paths are marked lenient.
 */
export function connect(g: AtlasGraph, from: End, to: End): Path[] {
  const A = g.members(from), B = g.members(to);
  const strict = search(g, A, B, false);
  const found = strict.length ? strict : search(g, A, B, true);
  return found.sort((a, b) => b.weakest - a.weakest || b.said - a.said || a.nodes.length - b.nodes.length);
}

function search(g: AtlasGraph, A: Set<number>, B: Set<number>, lenient: boolean): Path[] {
  const { strong_link, max_steps, hub_penalty, alternatives } = g.data.connect, nodes = g.data.nodes;
  const usable = (L: Link) => L.stated.length > 0 || (L.n >= 2 && (lenient || weight(L) >= strong_link)) || (lenient && L.n >= 1);
  const out: Path[] = [], banned = new Set<number>();
  for (let round = 0; round < alternatives; round++) {
    const dist = new Map<number, number>(), prev = new Map<number, number>(), hops = new Map<number, number>(), done = new Set<number>();
    for (const a of A) if (!banned.has(a)) { dist.set(a, 0); hops.set(a, 0); }
    let goal: number | null = null;
    for (;;) {
      let u: number | null = null, du = Infinity;
      for (const [x, d] of dist) if (!done.has(x) && d < du) { u = x; du = d; }
      if (u == null) break;
      done.add(u);
      if (B.has(u) && !A.has(u)) { goal = u; break; }
      if (hops.get(u)! >= max_steps) continue;
      for (const [v, L] of g.adj[u]) {
        if (banned.has(v) || !usable(L) || (!B.has(v) && nodes[v].broad)) continue;
        const nd = du + 1 / weight(L) + (B.has(v) ? 0 : hub_penalty * Math.log(1 + nodes[v].degree));
        if (nd < (dist.get(v) ?? Infinity)) { dist.set(v, nd); prev.set(v, u); hops.set(v, hops.get(u)! + 1); }
      }
    }
    if (goal == null) break;
    const p = [goal];
    while (prev.has(p[0])) p.unshift(prev.get(p[0])!);
    const steps = p.slice(1).map((v, i) => g.adj[p[i]].get(v)!);
    out.push({ nodes: p.map((i) => nodes[i].id), cost: dist.get(goal)!, weakest: Math.min(...steps.map(weight)),
      said: steps.filter((L) => L.stated.length).length, regions: [...new Set(p.map((i) => nodes[i].region))], lenient });
    const middle = p.slice(1, -1);
    if (middle.length) middle.forEach((x) => banned.add(x));
    else if (A.size === 1 && B.size === 1) break;
    else { if (A.size > 1) banned.add(p[0]); if (B.size > 1) banned.add(p.at(-1)!); }
  }
  return out;
}
