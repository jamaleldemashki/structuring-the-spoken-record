// The Philosophers' Table: what the app does with table.json (views/table.py computed the ranking
// and the stances). Here only: arranging the seats, finding a thinker's place, the stated relations
// between the thinkers at the table, and the words for each stance. No ranking or classification is
// done again here; nothing depends on the corpus.
import type { Edge } from "../types.ts";
import type { PhilosophersTable, Stance, TableConcept, TableSeat } from "./data.ts";

/** How each stance is named and drawn. The basis says what in the data gives it. */
export const STANCE: Record<Stance, { label: string; token: string; basis: (s: PhilosophersTable["settings"]) => string }> = {
  supportive: { label: "Supportive", token: "var(--hue-3)", basis: (s) => `stated: ${words(s.supportive)}` },
  critical: { label: "Critical", token: "var(--hue-2)", basis: (s) => `stated: ${words(s.critical)}` },
  mixed: { label: "Mixed", token: "var(--s7)", basis: () => "stated both ways" },
  introduced: { label: "Put it forward", token: "var(--hue-1)",
    basis: (s) => `stated: ${words(s.introduced ?? [])}, which does not say whether they held it` },
  unspecified: { label: "View, direction not stated", token: "var(--ink-2)",
    basis: (s) => `stated: ${words(s.unspecified ?? s.neutral ?? [])}, not whether for or against` },
  undetermined: { label: "Undetermined", token: "var(--neutral-3)", basis: () => "named together only, no stated position" },
};
export const STANCE_ORDER: Stance[] = ["supportive", "critical", "mixed", "introduced", "unspecified", "undetermined"];

/** The stances this table's settings can give: one with no predicate mapped to it is left out of
 *  the legend (HoP has no predicate that states support, so neither supportive nor mixed). */
export function stancesOf(s: PhilosophersTable["settings"]): Stance[] {
  const has = (list?: string[]) => !!list?.length;
  return STANCE_ORDER.filter((st) => st === "undetermined" || (st === "mixed" ? has(s.supportive) && has(s.critical)
    : st === "unspecified" ? has(s.unspecified ?? s.neutral) : has(s[st as "supportive" | "critical" | "introduced"])));
}

/** Data exported before 2026-12 called an undirected view "neutral" and put "introduced" under
 *  supportive; such a file is read in the current words so it does not claim more than it says. */
export function currentStances(table: PhilosophersTable): PhilosophersTable {
  if (table.settings.unspecified) return table;
  // The old default: "introduced" was the only supportive predicate. Then supportive meant put
  // forward, and mixed meant put forward and rejected, which is critical now.
  const old = table.settings.supportive.length === 1 && table.settings.supportive[0] === "introduced";
  const now: Record<string, Stance> = { neutral: "unspecified", ...(old ? { supportive: "introduced", mixed: "critical" } : {}) };
  const fix = (seat: TableSeat): TableSeat => (seat.stance in now ? { ...seat, stance: now[seat.stance] } : seat);
  const settings = { ...table.settings, unspecified: table.settings.neutral ?? [],
    ...(old ? { supportive: [], introduced: ["introduced"] } : {}) };
  return { ...table, settings, stances: stancesOf(settings),
    concepts: table.concepts.map((c) => ({ ...c, seats: c.seats.map(fix), guests: c.guests.map(fix) })) };
}

const words = (predicates: string[]) => predicates.map((p) => p.replaceAll("_", " ")).join(", ");

export type Place =
  | { kind: "thinker"; seat: TableSeat; guest: boolean }
  | { kind: "empty" }
  | { kind: "free" };

/** The places around the table: the ranked thinkers, empty places when fewer are eligible, and the
 *  free place last, taken by the invited guest if there is one. */
export function arrange(concept: TableConcept, seats: number, guest: TableSeat | null): Place[] {
  const places: Place[] = concept.seats.slice(0, seats).map((seat) => ({ kind: "thinker", seat, guest: false }));
  while (places.length < seats) places.push({ kind: "empty" });
  places.push(guest ? { kind: "thinker", seat: guest, guest: true } : { kind: "free" });
  return places;
}

/** Where place i of n sits: clockwise from the top, as a unit vector. */
export function placeAt(i: number, n: number): { x: number; y: number; angle: number } {
  const angle = -Math.PI / 2 + (i * 2 * Math.PI) / n;
  return { x: Math.cos(angle), y: Math.sin(angle), angle };
}

/** A thinker's row at a concept, seated or among the guests. */
export const seatOf = (concept: TableConcept, id: string): TableSeat | undefined =>
  concept.seats.find((s) => s.id === id) ?? concept.guests.find((s) => s.id === id);

export function stanceCounts(seats: TableSeat[]): Map<Stance, number> {
  const out = new Map<Stance, number>(STANCE_ORDER.map((s) => [s, 0]));
  for (const s of seats) out.set(s.stance, out.get(s.stance)! + 1);
  return out;
}

/** Width of the line from the concept to a seat: by passages, on a root scale, so the most
 *  discussed thinker does not drown the others. */
export const lineWidth = (passages: number, most: number) => 1 + 4 * Math.sqrt(passages / Math.max(1, most));

export interface Tie { a: string; b: string; label: string; against: boolean; evidence: string[] }

/** Stated, verified relations between the thinkers at the table, from the archive's graph. */
export function tiesAmong(ids: string[], edgesOf: Map<string, Edge[]>, statuses: string[], against: string[]): Tie[] {
  const here = new Set(ids), seen = new Set<string>(), out: Tie[] = [];
  for (const id of ids) {
    for (const e of edgesOf.get(id) ?? []) {
      if (e.kind !== "relation" || seen.has(e.id) || !statuses.includes(e.status)) continue;
      if (!here.has(e.source) || !here.has(e.target) || e.source === e.target) continue;
      seen.add(e.id);
      out.push({ a: e.source, b: e.target, label: e.label, against: against.includes(e.predicate), evidence: e.evidence });
    }
  }
  return out;
}
