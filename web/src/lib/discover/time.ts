import type { ConceptsInTime, PeriodTest } from "./data.ts";

export interface Row { pid: string; ep: string; w: Record<string, number>; cs: string[]; ppl: string[]; schools: string[] }
export interface Stats { rows: Row[]; N: number[]; W: Map<string, number[]>; eps: Set<string>[] }

export const rowsOf = (data: ConceptsInTime): Row[] =>
  Object.entries(data.passages).map(([pid, [ep, w, cs, ppl, schools]]) => ({ pid, ep, w, cs, ppl, schools }));

/** Placed passages per period, and each concept's weight per period, optionally only where a school is named. */
export function stats(data: ConceptsInTime, rows: Row[], school = ""): Stats {
  const K = data.periods.length, N = Array(K).fill(0), eps = data.periods.map(() => new Set<string>()), W = new Map<string, number[]>();
  for (const r of rows) {
    if (school && !r.schools.includes(school)) continue;
    for (const [k, w] of Object.entries(r.w)) {
      N[+k] += w; eps[+k].add(r.ep);
      for (const c of r.cs) { if (!W.has(c)) W.set(c, Array(K).fill(0)); W.get(c)![+k] += w; }
    }
  }
  return { rows: school ? rows.filter((r) => r.schools.includes(school)) : rows, N, W, eps };
}

/** A concept's share of a period's passages. Periods are compared by share, so big periods do not look bigger. */
export const share = (st: Stats, c: string, k: number) => (st.N[k] ? (st.W.get(c)?.[k] ?? 0) / st.N[k] : 0);

/** What a concept is named with in one period, by passage weight; only what is named with it at least once. */
export function company(st: Stats, c: string, k: number, n = 10) {
  const nb = new Map<string, number>();
  for (const r of st.rows) {
    const w = r.w[k];
    if (!w || !r.cs.includes(c)) continue;
    for (const o of r.cs) if (o !== c) nb.set(o, (nb.get(o) ?? 0) + w);
  }
  return [...nb].filter((x) => x[1] >= 0.99).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, n);
}

/** The people of a period most often named in its passages (with a concept, if given). */
export function periodPeople(data: ConceptsInTime, st: Stats, k: number, c: string | null, n: number) {
  const cnt = new Map<string, number>();
  for (const r of st.rows) if (r.w[k] && (!c || r.cs.includes(c))) for (const p of r.ppl) if (data.people_period[p] === k) cnt.set(p, (cnt.get(p) ?? 0) + 1);
  return [...cnt].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, n);
}

/** One edge of a stream: flat over each period (its measurement), an S curve between periods. */
export function streamEdge(xs: number[], ys: number[], half: number, reverse = false): string {
  const X = reverse ? [...xs].reverse() : xs, Y = reverse ? [...ys].reverse() : ys, s = reverse ? -1 : 1;
  let d = "";
  X.forEach((x, i) => {
    const out = i === 0 ? 1.6 : 1, last = i === X.length - 1 ? 1.6 : 1;
    const a = x - s * half * out, b = x + s * half * last;
    if (i === 0) d += `${reverse ? "L" : "M"}${a},${Y[i]}`;
    else { const p = X[i - 1] + s * half, m = (p + a) / 2; d += `C${m},${Y[i - 1]} ${m},${Y[i]} ${a},${Y[i]}`; }
    d += `L${b},${Y[i]}`;
  });
  return d;
}
export const streamPath = (xs: number[], top: number[], bottom: number[], half: number) => streamEdge(xs, top, half) + streamEdge(xs, bottom, half, true) + "Z";

/** The outcome of a test of wording between two periods at a false discovery rate of 0.05: from
 *  its q-values (adjusted for the many tests of the view), or from its p-values in older data. */
export type Outcome = "same" | "differs" | "general" | "beyond";
export function outcome(t: PeriodTest, alpha = 0.05): Outcome {
  const p = t.q ?? t.p, control = t.control_q !== undefined ? t.control_q : t.control;
  if (p >= alpha) return "same";
  if (control == null) return "differs";
  return control >= alpha ? "general" : "beyond";
}
export const OUTCOME_LABEL: Record<Outcome, string> = {
  same: "No difference in wording shown",
  differs: "Wording differs; too few other sentences for the control",
  general: "Wording differs, but not shown to differ more than other talk about these periods",
  beyond: "Wording differs beyond talk about these periods in general",
};
