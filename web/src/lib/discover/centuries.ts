import type { Centuries } from "./data.ts";
import { contextOf, DEFAULT_CONTEXTUAL } from "../strength.ts";
import type { ContextualPolicy, Edge } from "../types.ts";

/** The key of a pair, the same either way round. */
export const pairKey = (a: string, b: string) => (a < b ? `${a}|${b}` : `${b}|${a}`);

/**
 * The "discussed together" pairs whose evidence is weak: one passage, several sentences apart
 * (strength.ts, `qualify`). The view leaves them out of a person's arcs as normal exploration
 * does, unless the filters include weak pairs. Data without sentence gaps has none.
 */
export function weakPairs(edges: Edge[], episodeOf: (passage: string) => string | undefined,
                          policy: ContextualPolicy = DEFAULT_CONTEXTUAL): Set<string> {
  const out = new Set<string>();
  for (const ed of edges) {
    if (ed.kind !== "co_discussed") continue;
    if (contextOf(ed, episodeOf, undefined, policy).evidenceClass === "weak") out.add(pairKey(ed.source, ed.target));
  }
  return out;
}

/** An arc between two places on the axis, above (together) or below (said) the line. */
export function arc(x1: number, x2: number, base: number, up: boolean, room: number): string {
  const h = Math.min(room, Math.abs(x2 - x1) * 0.55 + 8) * 1.33;
  const y = up ? base - h : base + h;
  return `M${x1} ${base} C${x1} ${y} ${x2} ${y} ${x2} ${base}`;
}

/** Who is drawn at a threshold: everyone in a pair that passes it, and everyone in a said relation. */
export function shown(data: Centuries, min: number) {
  const pairs = data.together.filter((t) => t.n >= min);
  const ids = new Set([...pairs.flatMap((t) => [t.a, t.b]), ...data.said.flatMap((s) => [s.a, s.b])]);
  return { pairs, people: data.people.filter((p) => ids.has(p.id)) };
}

/** A person's partners, most passages first, without the pairs in `leave` (weakPairs). */
export function partners(data: Centuries, id: string, leave: Set<string> = new Set()) {
  return data.together.filter((t) => (t.a === id || t.b === id) && !leave.has(pairKey(t.a, t.b)))
    .map((t) => ({ t, other: t.a === id ? t.b : t.a })).sort((x, y) => y.t.n - x.t.n);
}

/**
 * The years the axis covers. An end point is left out of the scale when its gap to the next one
 * is more than `share` of the span that remains, at most `most` from each end; it is then drawn at
 * the edge. A biblical figure dated 4000 BCE should not take a fifth of the width.
 */
export function axisRange(years: number[], share = 0.25, most = 2): [number, number] {
  const ys = [...years].sort((a, b) => a - b);
  let lo = 0, hi = ys.length - 1;
  for (let k = 0; k < most && hi - lo > 2; k++) if (ys[lo + 1] - ys[lo] > share * (ys[hi] - ys[lo + 1])) lo++; else break;
  for (let k = 0; k < most && hi - lo > 2; k++) if (ys[hi] - ys[hi - 1] > share * (ys[hi - 1] - ys[lo])) hi--; else break;
  return [ys[lo], ys[hi]];
}

/** The smallest threshold that leaves at most `most` pairs, so the first view stays readable. */
export function readableThreshold(ns: number[], most = 40): number {
  for (let t = 1; ; t++) if (ns.filter((n) => n >= t).length <= most) return t;
}

export type Anchor = "middle" | "start" | "end";

/**
 * Names below the line, in rows. In order of importance each name takes the first row where it
 * covers no name, no leader of a name further down passes through it, and its own leader passes
 * through no name of the rows above. It hangs centred on its leader, or else to the right or left
 * of it. Where no such place is left (a crowded century), it takes the first row where it only
 * covers no name; its leader then runs behind the names above, which stand on a halo. Only items
 * that `loose` allows get such a place. No name reaches beyond `bounds`.
 * Returns the row and the side of each placed item.
 */
export function labelRows<T>(items: T[], x: (t: T) => number, width: (t: T) => number, rows: number,
  { gap = 6, loose = () => true, bounds = [-Infinity, Infinity] }: { gap?: number; loose?: (t: T) => boolean; bounds?: [number, number] } = {}): Map<T, { row: number; anchor: Anchor }> {
  const spans: [number, number][][] = Array.from({ length: rows }, () => []);
  const leaders: [number, number][] = []; // x and row of every placed leader
  const out = new Map<T, { row: number; anchor: Anchor }>();
  const clear = (r: number, cx: number) => spans.slice(0, r).every((row) => row.every(([p, q]) => cx <= p - 2 || cx >= q + 2));
  for (const it of items) {
    const cx = x(it), w = width(it);
    const sides = ([["middle", cx - w / 2, cx + w / 2], ["start", cx - 3, cx + w], ["end", cx - w, cx + 3]] as [Anchor, number, number][])
      .filter(([, a, b]) => a >= bounds[0] && b <= bounds[1]);
    for (const strict of loose(it) ? [true, false] : [true]) {
      let done = false;
      for (let r = 0; r < rows && !done; r++) {
        if (strict && !clear(r, cx)) break;
        for (const [anchor, a0, b0] of sides) {
          const a = a0 - gap / 2, b = b0 + gap / 2;
          if (spans[r].every(([p, q]) => b <= p || a >= q) && (!strict || leaders.every(([lx, lr]) => lr <= r || lx <= a || lx >= b))) {
            spans[r].push([a, b]); leaders.push([cx, r]); out.set(it, { row: r, anchor }); done = true; break;
          }
        }
      }
      if (done) break;
    }
  }
  return out;
}

/** An arc above the line whose height grows with the distance and levels off at `room`. */
export function riseArc(x1: number, x2: number, base: number, room: number, reach: number): string {
  const h = room * (1 - Math.exp(-Math.abs(x2 - x1) / reach)) / 0.75;
  return `M${x1} ${base} C${x1} ${base - h} ${x2} ${base - h} ${x2} ${base}`;
}
