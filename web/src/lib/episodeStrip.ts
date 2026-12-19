// The episode strip of a topic's details: one bar per episode of the archive in order of
// publication, its height the passages about the topic in that episode. With hundreds of episodes
// a bar is under a pixel wide, so the strip zooms. This file is the arithmetic of its window; the
// drawing is EpisodeStrip.svelte.
//
// The window is measured in episodes: `lo` is the first episode in view (may be fractional while
// gliding) and `span` how many are in view. Everything is pure, so it is tested without a page.

export interface StripView { lo: number; span: number }

/** The fewest episodes a window shows, so even zoomed in fully the strip keeps some context. */
export const MIN_SPAN = 8;

/** A window kept within the archive: never narrower than MIN_SPAN (or all, when fewer), never past the ends. */
export function clampView(v: StripView, n: number): StripView {
  const span = Math.min(n, Math.max(Math.min(MIN_SPAN, n), v.span));
  return { lo: Math.max(0, Math.min(n - span, v.lo)), span };
}

/** Zoom by `factor` (above 1 zooms in) keeping the episode under `at` (0..1 across the strip) in place. */
export function zoomAt(v: StripView, n: number, factor: number, at: number): StripView {
  const pivot = v.lo + at * v.span;
  const span = Math.min(n, Math.max(Math.min(MIN_SPAN, n), v.span / factor));
  return clampView({ lo: pivot - at * span, span }, n);
}

/** Move the window by `episodes` (positive moves later in time). */
export const panBy = (v: StripView, n: number, episodes: number): StripView => clampView({ lo: v.lo + episodes, span: v.span }, n);

/** A window that shows episode i, moving as little as possible; centred when it has to jump. */
export function reveal(v: StripView, n: number, i: number): StripView {
  if (i >= v.lo && i + 1 <= v.lo + v.span) return v;
  return clampView({ lo: i + 0.5 - v.span / 2, span: v.span }, n);
}

/** The episode under a point `x` pixels into a strip `width` pixels wide. */
export const indexAt = (v: StripView, width: number, x: number, n: number): number =>
  Math.max(0, Math.min(n - 1, Math.floor(v.lo + (x / Math.max(1, width)) * v.span)));

/** The episode the pointer means: the one under it, or the nearest episode with passages within
 *  `reach` pixels, so a thin bar between empty ones is easy to hit. Null when nothing is near. */
export function aimAt(v: StripView, width: number, x: number, counts: number[], reach: number): number | null {
  const n = counts.length;
  if (!n) return null;
  const under = indexAt(v, width, x, n);
  if (counts[under]) return under;
  const per = width / v.span;
  const steps = Math.max(1, Math.ceil(reach / Math.max(per, 0.01)));
  let best: number | null = null, bestD = Infinity;
  for (let i = Math.max(0, under - steps); i <= Math.min(n - 1, under + steps); i++) {
    if (!counts[i]) continue;
    const d = Math.abs((i + 0.5 - v.lo) * per - x);
    if (d <= reach && d < bestD) { best = i; bestD = d; }
  }
  return best;
}

/** The next episode with passages from i in direction dir (+1 or -1), or i when there is none. */
export function stepMentioned(counts: number[], i: number | null, dir: 1 | -1): number | null {
  const n = counts.length;
  let j = i === null ? (dir > 0 ? -1 : n) : i;
  for (j += dir; j >= 0 && j < n; j += dir) if (counts[j]) return j;
  return i;
}

/** Year labels under the strip: at the first episode of each year in view, left out where they
 *  would crowd the one before (`gap` pixels at least between label starts). */
export function yearTicks(dates: (string | null)[], v: StripView, width: number, gap: number): { x: number; label: string }[] {
  const out: { x: number; label: string }[] = [];
  const per = width / v.span;
  let last: string | null = null;
  for (let i = 0; i < dates.length; i++) {
    const y = dates[i]?.slice(0, 4) ?? null;
    if (!y || y === last) continue;
    last = y;
    const x = (i - v.lo) * per;
    // A label starts at its tick and needs about 28 pixels; one that would run off the end is left out.
    if (x < 0 || x > width - 30) continue;
    if (out.length && x - out[out.length - 1].x < gap) continue;
    out.push({ x, label: y });
  }
  return out;
}

/** The short number of an episode for a label on its bar: the digits of its code, else its place. */
export const episodeNumber = (code: string | undefined, i: number): string => code?.match(/\d+/)?.[0] ?? String(i + 1);
