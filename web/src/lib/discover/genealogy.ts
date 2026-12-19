import type { Genealogy } from "./data.ts";

type Line = Genealogy["lines"][number];

export function degrees(lines: Line[]): Map<string, number> {
  const d = new Map<string, number>();
  for (const l of lines) for (const id of [l.later, l.earlier]) d.set(id, (d.get(id) ?? 0) + 1);
  return d;
}

/**
 * The family around one thinker: predecessors in columns to the left (negative steps), successors
 * to the right. A column keeps the `perColumn` thinkers with most relations, so a busy figure stays
 * readable; someone reached on both sides stays at the step nearest the centre, earlier side first.
 */
export function family(lines: Line[], centre: string, depth = 2, perColumn = 9) {
  const degree = degrees(lines);
  const reach = (back: boolean) => {
    const steps = new Map<string, number>([[centre, 0]]), used = new Set<Line>();
    let ring = [centre];
    for (let d = 1; d <= depth && ring.length; d++) {
      const next: string[] = [];
      for (const id of ring) for (const l of lines) {
        const [here, there] = back ? [l.later, l.earlier] : [l.earlier, l.later];
        if (here !== id) continue;
        used.add(l);
        if (!steps.has(there)) { steps.set(there, back ? -d : d); next.push(there); }
      }
      next.sort((a, b) => (degree.get(b) ?? 0) - (degree.get(a) ?? 0) || a.localeCompare(b));
      for (const id of next.slice(perColumn)) steps.delete(id);
      ring = next.slice(0, perColumn);
    }
    return { steps, used };
  };
  const up = reach(true), down = reach(false);
  const step = new Map(up.steps);
  for (const [id, d] of down.steps) if (!step.has(id) || d < -step.get(id)!) step.set(id, d);
  const drawn = [...new Set([...up.used, ...down.used])].filter((l) => step.has(l.later) && step.has(l.earlier));
  const columns = new Map<number, string[]>();
  for (const [id, d] of step) columns.set(d, [...(columns.get(d) ?? []), id]);
  return { step, lines: drawn, columns: [...columns.entries()].sort((a, b) => a[0] - b[0]), degree };
}
