import type { AreaProfile, Fingerprints } from "./data.ts";

export type Basis = "archive" | "episodes";
export type Evidence = "none" | "thin" | "ok";

export const evidenceOf = (a: AreaProfile, thin: number): Evidence => (a.passages === 0 ? "none" : a.passages < thin ? "thin" : "ok");

/** The log2 ratio against the basis. No evidence sits on the baseline, so it never looks like a low score;
 *  nor does an area with nothing to compare with (null). */
export const score = (a: AreaProfile, basis: Basis) => (a.passages === 0 ? 0 : a[basis] ?? 0);

export const profile = (data: Fingerprints, id: string, basis: Basis) => data.people[id].areas.map((a) => score(a, basis));

export function cosine(a: number[], b: number[]): number {
  let d = 0, x = 0, y = 0;
  a.forEach((v, i) => { d += v * b[i]; x += v * v; y += b[i] * b[i]; });
  return d / Math.sqrt(x * y || 1);
}

/** Everyone else by how alike their shapes are, most alike first. */
export function alike(data: Fingerprints, id: string, basis: Basis) {
  const mine = profile(data, id, basis);
  return Object.keys(data.people).filter((x) => x !== id).map((x) => ({ id: x, c: cosine(mine, profile(data, x, basis)) })).sort((p, q) => q.c - p.c);
}

/** The radar's radius for a log2 ratio: a shared scale from a quarter to four times, clipped. */
export const radius = (s: number, R: number) => R * (0.05 + (0.95 * (Math.max(-2, Math.min(2, s)) + 2)) / 4);

export const times = (s: number) => { const x = 2 ** s; return x >= 10 ? `${Math.round(x)}×` : `${x.toFixed(x < 1 ? 2 : 1)}×`; };
