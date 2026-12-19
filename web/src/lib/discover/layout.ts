// Drawing helpers the views share: labels that never overlap, and dots that never sit on each other.

export interface Box { x0: number; x1: number; y0: number; y1: number }
const overlaps = (a: Box, b: Box) => a.x0 < b.x1 && a.x1 > b.x0 && a.y0 < b.y1 && a.y1 > b.y0;

/**
 * Which of the candidates get a visible label: in the given order (most important first), each
 * one that does not cover an earlier label. `always` are labelled whatever they cover.
 */
export function freeLabels<T>(candidates: T[], box: (c: T) => Box, always: (c: T) => boolean = () => false, taken: Box[] = []): Set<T> {
  const out = new Set<T>();
  const boxes = [...taken];
  for (const c of candidates) {
    const b = box(c);
    if (always(c) || !boxes.some((o) => overlaps(o, b))) { boxes.push(b); out.add(c); }
  }
  return out;
}

/** Dots on a line, nudged up and down from it in turn until they do not overlap (largest first). */
export function swarm<T extends { x: number; r: number }>(items: T[], gap = 1.5, step = 4): (T & { dy: number })[] {
  const placed: (T & { dy: number })[] = [];
  for (const it of [...items].sort((a, b) => b.r - a.r)) {
    let dy = 0;
    const free = (y: number) => placed.every((m) => Math.hypot(m.x - it.x, m.dy - y) > m.r + it.r + gap);
    for (let k = 1; !free(dy) && k < 80; k++) dy = (k % 2 ? 1 : -1) * Math.ceil(k / 2) * step;
    placed.push({ ...it, dy });
  }
  return placed;
}

/** Rough width of a label in pixels, for placing it before it is drawn. */
export const textWidth = (text: string, size = 12) => text.length * size * 0.56 + 4;
