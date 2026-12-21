import type { Life } from "./types.ts";

export function formatTime(seconds: number | null): string {
  if (seconds === null) return "--:--";
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const mm = String(m).padStart(2, "0"), ss = String(r).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

export const formatYear = (y: number) => (y < 0 ? `${-y} BCE` : String(y));

/** Inclusive year range for drawing and the overlap filter. A single year if one end is unknown. */
export function lifeRange(life: Life, now = new Date().getFullYear()): [number, number] {
  const start = life.start ?? life.end!;
  const end = life.living ? now : life.end ?? start;
  return [start, end];
}

export function lifeLabel(life: Life | undefined): string | null {
  if (!life) return null;
  const c = life.approximate ? "c. " : "";
  const prefix = life.basis === "floruit" ? "active " : "";
  if (life.start !== null && life.living) return `born ${c}${formatYear(life.start)}`;
  if (life.start !== null && life.end !== null) return `${prefix}${c}${formatYear(life.start)} – ${formatYear(life.end)}`;
  if (life.start !== null) return `${life.basis === "floruit" ? "active from" : "born"} ${c}${formatYear(life.start)}`;
  return `${life.basis === "floruit" ? "active until" : "died"} ${c}${formatYear(life.end!)}`;
}

export interface Segment {
  text: string;
  mark: boolean;
  /** The topic this text names, when names are linked. */
  id?: string;
  /** Inside the sentence that says it (``focus`` of ``highlight``). */
  said?: boolean;
}

/**
 * A readable excerpt around one or more mentions, cut at word boundaries, with every
 * range inside the window marked. Ranges are passage-relative character offsets. Text inside one
 * of the `names` (in order, not overlapping) carries that name's id, so it can become a link.
 */
export function highlight(text: string, ranges: { start: number; end: number }[], radius = 120,
  names: { start: number; end: number; id: string }[] = [], focus: { start: number; end: number } | null = null): Segment[] {
  const sorted = [...ranges].sort((x, y) => x.start - y.start);
  // The excerpt holds the whole sentence that says it, with the context around it.
  const first = Math.min(sorted[0]?.start ?? focus?.start ?? 0, focus?.start ?? Infinity);
  const last = Math.max(sorted.length ? Math.max(...sorted.map((r) => r.end)) : 0, focus?.end ?? 0);
  let a = Math.max(0, first - radius), b = Math.min(text.length, last + radius);
  if (a > 0) a = text.indexOf(" ", a) + 1 || a;
  if (b < text.length) { const cut = text.lastIndexOf(" ", b); if (cut > last) b = cut; }
  const squash = (s: string) => s.replace(/\s+/g, " ");
  const out: Segment[] = [];
  // Adds a stretch of text, cut where a name begins or ends.
  const add = (from: number, to: number, mark: boolean) => {
    const piece = (x: number, y: number, id?: string) => {
      // Cut again where the sentence that says it begins and ends.
      const cuts = focus ? [x, ...[focus.start, focus.end].filter((c) => c > x && c < y), y] : [x, y];
      for (let i = 0; i + 1 < cuts.length; i++) {
        const part = text.slice(cuts[i], cuts[i + 1]);
        if (!part) continue;
        const said = !!focus && cuts[i] >= focus.start && cuts[i + 1] <= focus.end;
        out.push({ text: mark ? part : squash(part), mark, ...(id ? { id } : {}), ...(said ? { said } : {}) });
      }
    };
    let at = from;
    for (const n of names) {
      if (n.end <= at || n.start >= to) continue;
      if (n.start > at) piece(at, n.start);
      piece(Math.max(at, n.start), Math.min(to, n.end), n.id);
      at = Math.min(to, n.end);
    }
    piece(at, to);
  };
  let pos = a;
  for (const r of sorted) {
    if (r.start < pos) continue;
    add(pos, r.start, false);
    add(r.start, r.end, true);
    pos = r.end;
  }
  add(pos, b, false);
  // The dots of a cut stay outside a name, so they don't become part of its link, and outside
  // the sentence that says it.
  if (a > 0) {
    if (out[0].id || out[0].said) out.unshift({ text: "…", mark: false });
    else out[0].text = "…" + out[0].text.trimStart();
  }
  if (b < text.length) {
    if (out.at(-1)!.id || out.at(-1)!.said) out.push({ text: "…", mark: false });
    else out[out.length - 1].text = out[out.length - 1].text.trimEnd() + "…";
  }
  return out.filter((s) => s.text);
}

export function plural(n: number, word: string, many = `${word}s`): string {
  return `${n} ${n === 1 ? word : many}`;
}

/** A day as it is read: "22 Nov 2015". Partial dates keep what they have. */
export function formatDay(iso: string | null | undefined): string {
  if (!iso) return "";
  const [y, m, d] = iso.split("-").map(Number);
  if (!m) return String(y);
  const month = new Date(Date.UTC(y, m - 1, 1)).toLocaleString("en", { month: "short", timeZone: "UTC" });
  return d ? `${d} ${month} ${y}` : `${month} ${y}`;
}

/**
 * The narrowest width, between min and max, at which a text breaks into at most two lines, breaking
 * only between words (as the browser does). At max it may still need more; the caller clamps it.
 */
export function twoLineWidth(text: string, measure: (t: string) => number, min: number, max: number): number {
  const words = text.split(/\s+/).filter(Boolean);
  const lines = (width: number) => {
    let n = 1, line = "";
    for (const w of words) {
      const next = line ? `${line} ${w}` : w;
      if (line && measure(next) > width) { n++; line = w; } else line = next;
    }
    return n;
  };
  if (lines(min) <= 2) return min;
  let lo = min, hi = max;
  while (hi - lo > 1) { const mid = Math.floor((lo + hi) / 2); if (lines(mid) <= 2) hi = mid; else lo = mid; }
  return hi;
}
