// Asking the archive a question, for example "Is there any relation between Thomas Aquinas
// and Aristotle when it comes to the soul?".
//
// The question is read in two ways. Names are found by matching the words of the question
// against the names of the entities, allowing a small typo ("Auinas"), because for names
// that is more reliable than any vector. What is left ("when it comes to") is not a name;
// those words are compared by meaning with the names of concepts, schools and works, so a
// word that is not in the archive ("mind") can still lead to one that is ("intellect").
// The whole question is then compared with the passages to put the best evidence first.
// Nothing is generated: the answer is the items, their links and the passages.
import type { Claim, Dataset, Entity, Index } from "./types.ts";

export interface NameHit {
  entity: Entity;
  /** The words of the question that named it. */
  text: string;
  /** True when the words were a near miss (a typo) rather than the exact name. */
  fuzzy: boolean;
}

export interface Parsed {
  names: NameHit[];
  /** Runs of content words that named nothing. They are compared by meaning. */
  rest: string[];
}

// Small words of English that never name anything on their own.
const STOP = new Set(("a an the and or but of to in on at by for with from about into over as is are was were be been being " +
  "do does did done has have had there here this that these those it its they them their he him his she her we us our you " +
  "your i me my what which who whom whose when where why how any some all each every no not than then so if whether can could " +
  "would should will shall may might must very more most also just only between among comes come came").split(" "));
// Words that frame a question but are not its subject ("the relation between A and B").
const FRAME = new Set(("relation relations relationship relationships connection connections connected link links linked " +
  "difference differences differ compare compared comparison similar similarity similarities related relate tell show find " +
  "anything something think thought say says said view views discuss discussed discussion talk talks talked mention mentioned " +
  "according regarding concerning respect matter question").split(" "));

export function words(text: string): string[] {
  return text.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").match(/[a-z0-9]+(?:['’][a-z]+)?/g) ?? [];
}

const content = (w: string) => !STOP.has(w) && !FRAME.has(w);

/** Edit distance with swaps, stopped early once it is over `max`. */
export function distance(a: string, b: string, max: number): number {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let prev2: number[] = [], prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    let best = i;
    for (let j = 1; j <= b.length; j++) {
      let d = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d = Math.min(d, prev2[j - 2] + 1);
      row.push(d);
      best = Math.min(best, d);
    }
    if (best > max) return max + 1;
    [prev2, prev] = [prev, row];
  }
  return prev[b.length];
}

/** Typos allowed for a name of this length: none for short names, where a typo is another word. */
const allowed = (length: number) => (length >= 9 ? 2 : length >= 5 ? 1 : 0);

/**
 * The names of every item that can be shown, as word lists. An item is reachable by its
 * label and every other spelling the podcast used. General words ("philosopher") are left
 * out, they have no links to show.
 */
export function nameIndex(ds: Dataset): Map<string, Entity[]> {
  const out = new Map<string, Entity[]>();
  for (const e of ds.entities) {
    if (e.generic) continue;
    for (const name of new Set([e.label, ...e.aliases])) {
      const key = words(name).filter((w, i, all) => !(i === 0 && w === "the" && all.length > 1)).join(" ");
      if (!key || words(name).every((w) => STOP.has(w))) continue;
      out.set(key, [...(out.get(key) ?? []), e]);
    }
  }
  // When one spelling fits several items, the one the podcast talks about most comes first.
  for (const list of out.values()) list.sort((a, b) => b.mention_count - a.mention_count);
  return out;
}

/**
 * Names in the question, longest first so "Thomas Aquinas" wins over "Thomas", and the
 * content words left over. Each item is found once.
 */
export function parseQuestion(question: string, names: Map<string, Entity[]>): Parsed {
  const ws = words(question);
  const used = new Array(ws.length).fill(false);
  const found = new Map<string, NameHit>();
  const byLength = new Map<number, string[]>();
  for (const key of names.keys()) {
    const n = key.split(" ").length;
    byLength.set(n, [...(byLength.get(n) ?? []), key]);
  }
  for (let n = 4; n >= 1; n--) {
    for (let i = 0; i + n <= ws.length; i++) {
      if (used.slice(i, i + n).some(Boolean)) continue;
      const gram = ws.slice(i, i + n);
      // A name has to start and end with a content word: "of Hales" or "the soul of" are not names.
      if (!content(gram[0]) || !content(gram[n - 1])) continue;
      const key = gram.join(" ");
      let hit = names.get(key)?.[0];
      let fuzzy = false;
      if (!hit && allowed(key.length)) {
        let best = allowed(key.length) + 1;
        for (const other of byLength.get(n) ?? []) {
          const d = distance(key, other, best - 1);
          if (d < best) { best = d; hit = names.get(other)![0]; fuzzy = true; }
        }
      }
      if (!hit || found.has(hit.id)) continue;
      found.set(hit.id, { entity: hit, text: key, fuzzy });
      used.fill(true, i, i + n);
    }
  }
  const rest: string[] = [];
  let run: string[] = [];
  ws.forEach((w, i) => {
    if (!used[i] && content(w)) run.push(w);
    else if (run.length) { rest.push(run.join(" ")); run = []; }
  });
  if (run.length) rest.push(run.join(" "));
  return { names: [...found.values()], rest };
}

/** Vectors as stored in search.json: int8 rows, base64 encoded. */
export function decodeVectors(data: string, dimension: number): Int8Array[] {
  const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
  const all = new Int8Array(bytes.buffer);
  const out: Int8Array[] = [];
  for (let i = 0; i + dimension <= all.length; i += dimension) out.push(all.subarray(i, i + dimension));
  return out;
}

/** Cosine of a normalized float vector with a stored int8 one. */
export function cosine(q: ArrayLike<number>, v: Int8Array): number {
  let dot = 0, norm = 0;
  for (let i = 0; i < v.length; i++) { dot += q[i] * v[i]; norm += v[i] * v[i]; }
  return norm ? dot / Math.sqrt(norm) : 0;
}

/** Items to show for the words that named nothing: the closest topic names by meaning. */
export function topicsByMeaning(vectors: Float32Array[], topics: { ids: string[]; vectors: Int8Array[] },
  floor: number, perPhrase = 1): { id: string; score: number }[] {
  const out = new Map<string, number>();
  for (const q of vectors) {
    topics.ids.map((id, i) => ({ id, score: cosine(q, topics.vectors[i]) }))
      .filter((t) => t.score >= floor).sort((a, b) => b.score - a.score).slice(0, perPhrase)
      .forEach((t) => out.set(t.id, Math.max(out.get(t.id) ?? 0, t.score)));
  }
  return [...out].map(([id, score]) => ({ id, score })).sort((a, b) => b.score - a.score);
}

/** Why a passage was chosen for an answer: each signal it scored on, in words a reader can check. */
export type ReasonKind = "relation" | "near" | "words" | "meaning" | "claim" | "items";
export interface Reason { kind: ReasonKind; text: string }

export interface Evidence {
  passageId: string;
  /** The asked-about items this passage mentions. */
  ids: string[];
  score: number;
  /** What else it scored on (rankEvidence), besides naming `ids`. */
  reasons?: Reason[];
}

/** How the signals are fused (reciprocal rank fusion, Cormack et al. 2009) and how varied the list is. */
export const RANKING = {
  version: "typed-names-tier/rrf-relation-near-words-claims-items-meaning/meaning-pool/diverse/2",
  k: 60,
  /** At most this many passages of one episode, and none next to one already chosen. */
  perEpisode: 2,
  /** Two passages this alike in meaning (cosine) count as one. */
  duplicate: 0.95,
  /** A passage among this many closest in meaning says so. */
  meaningRank: 10,
  /** Without asked items, the question's words are looked for in this many passages closest in meaning. */
  wordsWithout: 300,
  /** With a question vector, this many passages closest in meaning are candidates as well, whatever
   *  they name: a name read wrongly from the question does not shut out what answers it. */
  meaningPool: 200,
};

/** What else ranking can use (rankEvidence). */
export interface RankOptions {
  /** The items the reader named, as spelled in the archive: passages naming more of them come
   *  first. A name read with a typo forgiven, or a topic found by meaning, is one signal among the
   *  others instead. Without it every asked item counts here, as before. */
  tier?: string[];
  /** The question's phrases of several words that named nothing ("divine illumination"), matched as phrases. */
  phrases?: string[];
  /** The claims of the archive (claims.json): a passage with a claim about the asked items. */
  claims?: Claim[];
}

/** Words of a passage, for matching the question's own words: "soul" finds "souls". A phrase of
 *  several words is found when its words come in a row, the last one with a plural ending allowed. */
function termHits(text: string, terms: string[], phrases: string[] = []): Map<string, number> {
  const out = new Map<string, number>();
  if (!terms.length && !phrases.length) return out;
  const ws = words(text);
  for (const w of ws) {
    for (const t of terms) if (w === t || (w.startsWith(t) && w.length <= t.length + 2)) out.set(t, (out.get(t) ?? 0) + 1);
  }
  for (const phrase of phrases) {
    const parts = phrase.split(" "), last = parts.length - 1;
    for (let i = 0; i + last < ws.length; i++) {
      if (parts.every((p, j) => ws[i + j] === p || (j === last && ws[i + j].startsWith(p) && ws[i + j].length <= p.length + 2)))
        out.set(phrase, (out.get(phrase) ?? 0) + 1);
    }
  }
  return out;
}

/**
 * Passages for an answer. The candidates are combined before ranking: the passages naming an asked
 * item, and, with a question vector, the RANKING.meaningPool passages closest in meaning whatever
 * they name. The ones naming more of the items the reader typed (``options.tier``) come first: one
 * item more counts for more than anything else. Within that, six signals are ranked on their own and
 * fused by reciprocal rank (RANKING.k): a relation between two asked items stated in the passage;
 * two asked items named in one or adjacent sentences (the pipeline's sentence gaps); the question's
 * other words and phrases, weighted by how rare they are among the candidates; a claim the podcast
 * attributes about the asked items; asked items outside the tier (a typo forgiven, a topic found by
 * meaning); and closeness in meaning to the question. A signal a passage lacks adds nothing, and no
 * score is shown as a probability. The
 * list is then made varied: at most RANKING.perEpisode passages of an episode, none next to one
 * already chosen, none nearly the same in meaning; such passages come only when nothing else is
 * left. Without a question vector (the model could not load) meaning is left out. With no items,
 * every passage that names something is a candidate.
 */
export function rankEvidence(idx: Index, ids: string[], visible: Set<string>, question: Float32Array | null,
  passages: Map<string, Int8Array> | null, n = 6, terms: string[] = [], options: RankOptions = {}): Evidence[] {
  const wanted = new Set(ids);
  const tier = new Set(options.tier ?? ids);
  const candidates: { pid: string; hit: string[]; named: number }[] = [];
  const add = (pid: string, inside: Set<string> | undefined) => {
    const hit = [...(inside ?? [])].filter((id) => wanted.has(id));
    candidates.push({ pid, hit, named: hit.filter((id) => tier.has(id)).length });
  };
  for (const [pid, inside] of idx.passageEntities) {
    if (!visible.has(pid)) continue;
    // A question that names nothing is answered by meaning alone, over all passages.
    if (![...inside].some((id) => wanted.has(id)) && (wanted.size || !question)) continue;
    add(pid, inside);
  }
  // The passages closest in meaning are candidates too, whatever they name, so they are ranked
  // with the others instead of left out (RANKING.meaningPool).
  if (wanted.size && question && passages) {
    const listed = new Set(candidates.map((c) => c.pid));
    const close = [...passages].filter(([pid]) => visible.has(pid) && !listed.has(pid))
      .map(([pid, v]) => [pid, cosine(question, v)] as const).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, RANKING.meaningPool);
    for (const [pid] of close) add(pid, idx.passageEntities.get(pid));
  }
  const label = (id: string) => idx.entity.get(id)?.label ?? id;
  // Relations stated between two asked items, and pairs named close together, by passage.
  const stated = new Map<string, string[]>(), near = new Map<string, { gap: number; text: string }>();
  for (const id of wanted) {
    for (const ed of idx.edgesOf.get(id) ?? []) {
      if (ed.source !== id || !wanted.has(ed.target)) continue;
      if (ed.kind === "relation") {
        for (const p of ed.evidence) stated.set(p, [...(stated.get(p) ?? []), `${label(ed.source)} ${ed.label} ${label(ed.target)}`]);
      } else if (ed.gaps) {
        ed.evidence.forEach((p, i) => {
          const gap = ed.gaps![i];
          if (gap !== null && gap <= 1 && (near.get(p)?.gap ?? 2) > gap)
            near.set(p, { gap, text: `names ${label(ed.source)} and ${label(ed.target)} ${gap === 0 ? "in one sentence" : "in adjacent sentences"}` });
        });
      }
    }
  }
  const meaning = new Map<string, number>();
  if (question && passages) for (const { pid } of candidates) { const v = passages.get(pid); if (v) meaning.set(pid, cosine(question, v)); }
  // The question's own words: rarer ones among the candidates weigh more (an idf over the candidates).
  const found = new Map<string, Map<string, number>>(), df = new Map<string, number>();
  // A question naming nothing has every passage as a candidate; its words are only looked for in
  // those closest in meaning, so asking stays fast on a large archive.
  const scanned = wanted.size || !meaning.size ? candidates
    : [...candidates].sort((a, b) => (meaning.get(b.pid) ?? 0) - (meaning.get(a.pid) ?? 0)).slice(0, RANKING.wordsWithout);
  const phrases = options.phrases ?? [];
  if (terms.length || phrases.length) for (const { pid } of scanned) {
    const hits = termHits(idx.passage.get(pid)?.text ?? "", terms, phrases);
    if (hits.size) { found.set(pid, hits); for (const t of hits.keys()) df.set(t, (df.get(t) ?? 0) + 1); }
  }
  const lexical = new Map<string, number>();
  for (const [pid, hits] of found) {
    let score = 0;
    for (const [t, tf] of hits) score += Math.log(1 + candidates.length / df.get(t)!) * (tf / (tf + 1.2));
    lexical.set(pid, score);
  }
  const rankOf = (values: Map<string, number>) => {
    const order = [...values].filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    return new Map(order.map(([pid], i) => [pid, i + 1]));
  };
  // Claims the podcast attributes that concern the asked items: by their source, the one they
  // agree or disagree with, or an item named in their parts.
  const claimed = new Map<string, { n: number; text: string }>();
  if (options.claims && wanted.size) {
    const listed = new Set(candidates.map((c) => c.pid));
    for (const c of options.claims) {
      if (!listed.has(c.passage_id)) continue;
      const about = new Set([c.source, c.other, ...Object.values(c.slots).flatMap((s) => s.entities)].filter((x): x is string => !!x && wanted.has(x)));
      if (!about.size || (claimed.get(c.passage_id)?.n ?? 0) >= about.size) continue;
      claimed.set(c.passage_id, { n: about.size, text: `${c.source ? label(c.source) : "the narrator"} ${c.stance.replace("_", " ")}: “${c.proposition}”` });
    }
  }
  const ranks = {
    relation: rankOf(new Map([...stated].map(([p, l]) => [p, l.length]))),
    near: rankOf(new Map([...near].map(([p, x]) => [p, 2 - x.gap]))),
    words: rankOf(lexical),
    claim: rankOf(new Map([...claimed].map(([p, x]) => [p, x.n]))),
    // Asked items outside the tier: a name read with a typo forgiven, a topic found by meaning.
    items: rankOf(new Map(candidates.map((c) => [c.pid, c.hit.length - c.named]))),
    meaning: rankOf(new Map([...meaning].map(([p, v]) => [p, v + 2]))),
  };
  const fused = (pid: string) => Object.values(ranks).reduce((sum, r) => sum + (r.has(pid) ? 1 / (RANKING.k + r.get(pid)!) : 0), 0);
  const order = candidates.map((c) => ({ ...c, fused: fused(c.pid) }))
    .sort((a, b) => b.named - a.named || b.fused - a.fused || (meaning.get(b.pid) ?? 0) - (meaning.get(a.pid) ?? 0) || a.pid.localeCompare(b.pid));
  // A varied list: episodes, neighbours and near copies limited; the rest only if nothing else is left.
  const chosen: typeof order = [], held: typeof order = [];
  const perEpisode = new Map<string, number>();
  for (const c of order) {
    if (chosen.length >= n) break;
    const p = idx.passage.get(c.pid), v = passages?.get(c.pid);
    const crowded = p && ((perEpisode.get(p.episode_id) ?? 0) >= RANKING.perEpisode
      || chosen.some((o) => { const q = idx.passage.get(o.pid); return q?.episode_id === p.episode_id && Math.abs(q.index - p.index) === 1; }));
    const copy = v && chosen.some((o) => { const w = passages?.get(o.pid); return w && cosineInt(v, w) >= RANKING.duplicate; });
    if (crowded || copy) { held.push(c); continue; }
    chosen.push(c);
    if (p) perEpisode.set(p.episode_id, (perEpisode.get(p.episode_id) ?? 0) + 1);
  }
  for (const c of held) if (chosen.length < n) chosen.push(c);
  return chosen.map((c) => {
    const reasons: Reason[] = [];
    for (const text of stated.get(c.pid) ?? []) reasons.push({ kind: "relation", text: `states: ${text}` });
    if (near.has(c.pid)) reasons.push({ kind: "near", text: near.get(c.pid)!.text });
    if (claimed.has(c.pid)) reasons.push({ kind: "claim", text: `holds a claim: ${claimed.get(c.pid)!.text}` });
    const hits = found.get(c.pid);
    if (hits) reasons.push({ kind: "words", text: `uses ${[...hits.keys()].map((t) => `“${t}”`).join(", ")}` });
    if ((ranks.meaning.get(c.pid) ?? Infinity) <= RANKING.meaningRank) reasons.push({ kind: "meaning", text: "among the closest in meaning to the question" });
    return { passageId: c.pid, ids: c.hit, score: meaning.get(c.pid) ?? 0, reasons };
  });
}

/** Cosine of two stored int8 vectors. */
function cosineInt(a: Int8Array, b: Int8Array): number {
  let dot = 0, na = 0, nb = 0;
  for (let i = 0; i < a.length; i++) { dot += a[i] * b[i]; na += a[i] * a[i]; nb += b[i] * b[i]; }
  return na && nb ? dot / Math.sqrt(na * nb) : 0;
}

/** A question reads as a question, not as a name: several words, or a question mark. */
export const isQuestion = (text: string) => text.includes("?") || words(text).length >= 4;
