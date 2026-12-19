// What the passage into the map shows (Genesis.svelte): words said in the episodes, some of which
// turn into the topics they name, joined by the links the map draws between them.
//
// Everything comes from the corpus in view: the topics are those the map draws, chosen as one
// connected group from the map's own links (named relations count double); the links are only
// links the map draws; the words are cut from the transcripts, each topic's own word from a place
// where it was said. Nothing depends on the subject of the podcast, its types or its language.
// The choice is deterministic: the same corpus and filters give the same scene.

import type { Edge, Entity, Passage } from "./types.ts";

export const GENESIS = {
  /** Topics that are born out of the words, and the most links drawn between them. */
  seeds: 7,
  links: 12,
  /** Words floating in the space: per topic, the passages read and the fragments taken from each. */
  passagesPerSeed: 3,
  fragmentsPerPassage: 4,
  /** Fragments are one to this many words long, and a single word has at least minLetters. */
  maxWords: 3,
  minLetters: 4,
  /** The timeline, in ms from the press (Genesis.svelte). */
  time: {
    wordsIn: 220, wordsInSpread: 460,
    converge: 640, convergeSpread: 70 * 6, convergeFor: 620,
    nodeFor: 360,
    links: 1180, linksSpread: 380, linkFor: 360,
    restIn: 1250, restSpread: 520, restFor: 420,
    camera: [520, 1900] as [number, number],
    reveal: 1800, fadeOut: 380,
    /** Without the map's places by then, the words go and the map simply comes in. */
    waitForPlaces: 1400,
  },
  /** How far the camera stands back at first: the map's places scaled by this around the middle. */
  cameraFrom: 0.56,
} as const;

export type SceneSeed = { id: string; label: string; type: string; image: string | null; spoken: string[] };
export type SceneLink = { a: number; b: number; relation: boolean };
export type SceneWord = { text: string; x: number; y: number; z: number; seed: number | null };
export type Scene = { seeds: SceneSeed[]; links: SceneLink[]; words: SceneWord[] };

/** A small stable hash in [0, 1), so positions and choices are the same every time. */
export function unit(key: string): number {
  let h = 2166136261;
  for (let i = 0; i < key.length; i++) { h ^= key.charCodeAt(i); h = Math.imul(h, 16777619); }
  // Mixed once more, so keys that differ only at the end still land far apart.
  h ^= h >>> 16; h = Math.imul(h, 0x85ebca6b); h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae35); h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}

const WORD = /[\p{L}\p{N}][\p{L}\p{M}\p{N}'’-]*/gu;

/** Words of a text with their positions, in any script that separates words. */
function words(text: string): { w: string; at: number; end: number }[] {
  return [...text.matchAll(WORD)].map((m) => ({ w: m[0], at: m.index!, end: m.index! + m[0].length }));
}

/**
 * One connected group of topics out of the links the map draws. It starts from prefer, what the way
 * in asked for (the topic of an exploration, the ends and steps of a connection), as far as the
 * map draws them, and otherwise from the most linked topic.
 */
export function chooseSeeds(links: Edge[], usable: (id: string) => boolean, count: number = GENESIS.seeds, prefer: string[] = []): string[] {
  const weight = (ed: Edge) => (ed.kind === "relation" ? 2 : 1);
  const score = new Map<string, number>(), near = new Map<string, Map<string, number>>();
  for (const ed of links) {
    if (!usable(ed.source) || !usable(ed.target) || ed.source === ed.target) continue;
    for (const [a, b] of [[ed.source, ed.target], [ed.target, ed.source]]) {
      score.set(a, (score.get(a) ?? 0) + weight(ed));
      const m = near.get(a) ?? new Map<string, number>();
      m.set(b, Math.max(m.get(b) ?? 0, weight(ed)));
      near.set(a, m);
    }
  }
  const byScore = (a: string, b: string) => (score.get(b)! - score.get(a)!) || (a < b ? -1 : 1);
  const all = [...score.keys()].sort(byScore);
  if (!all.length) return [];
  const asked = [...new Set(prefer)].filter((id) => score.has(id)).slice(0, count);
  const chosen = asked.length ? asked : [all[0]], inSet = new Set(chosen);
  while (chosen.length < count) {
    // The candidate most tied to those already chosen, then the most linked overall.
    let best: string | null = null, bestTie = 0;
    for (const id of chosen) for (const [b] of near.get(id) ?? []) {
      if (inSet.has(b)) continue;
      let tie = 0;
      for (const c of chosen) tie += near.get(b)?.get(c) ?? 0;
      if (tie > bestTie || (tie === bestTie && best !== null && byScore(b, best) < 0) || best === null) { best = b; bestTie = tie; }
    }
    if (!best) break;
    chosen.push(best); inSet.add(best);
  }
  return chosen;
}

/**
 * The scene: topics, the links between them, and words. links are the links the map draws (only
 * these may be shown); entity and passage look items up; an entity is usable if the map shows it.
 */
export function chooseScene(links: Edge[], entity: (id: string) => Entity | undefined, passage: (id: string) => Passage | undefined,
  usable: (id: string) => boolean, cfg: typeof GENESIS = GENESIS, prefer: string[] = []): Scene {
  const ok = (id: string) => usable(id) && !!entity(id) && !entity(id)!.generic;
  // What was asked for is shown even if it is a generic topic: it is where the way in leads.
  const ids = chooseSeeds(links, (id) => ok(id) || (prefer.includes(id) && usable(id) && !!entity(id)), cfg.seeds, prefer);
  const at = new Map(ids.map((id, i) => [id, i]));
  const seeds: SceneSeed[] = [], wordsOut: SceneWord[] = [];
  ids.forEach((id, i) => {
    const e = entity(id)!;
    // Its occurrences in the order of the episodes, the passages read once each.
    const occ = e.occurrences.filter((o) => passage(o.passage_id)?.text);
    const spoken: string[] = [];
    for (const o of occ) {
      const s = passage(o.passage_id)!.text!.slice(o.start, o.end).trim();
      if (s && !spoken.some((x) => x.toLowerCase() === s.toLowerCase())) spoken.push(s);
      if (spoken.length >= 2) break;
    }
    if (!spoken.length) spoken.push(e.label);
    seeds.push({ id, label: e.label, type: e.type, image: e.image?.thumb ?? null, spoken });
    spoken.forEach((text, k) => wordsOut.push({ text, ...place(`${id}|spoken|${k}`), seed: i }));
    const read = [...new Set(occ.map((o) => o.passage_id))].slice(0, cfg.passagesPerSeed);
    for (const pid of read) {
      const ws = words(passage(pid)!.text!);
      if (!ws.length) continue;
      for (let f = 0; f < cfg.fragmentsPerPassage; f++) {
        const key = `${id}|${pid}|${f}`;
        const n = 1 + Math.floor(unit(key + "n") * cfg.maxWords);
        const start = Math.floor(unit(key) * Math.max(1, ws.length - n));
        const part = ws.slice(start, start + n);
        if (!part.length || (part.length === 1 && [...part[0].w].length < cfg.minLetters)) continue;
        const text = passage(pid)!.text!.slice(part[0].at, part.at(-1)!.end);
        wordsOut.push({ text, ...place(key), seed: null });
      }
    }
  });
  const sceneLinks = links
    .filter((ed) => at.has(ed.source) && at.has(ed.target) && ed.source !== ed.target)
    .sort((a, b) => Number(b.kind === "relation") - Number(a.kind === "relation") || (a.id < b.id ? -1 : 1))
    .slice(0, cfg.links)
    .map((ed) => ({ a: at.get(ed.source)!, b: at.get(ed.target)!, relation: ed.kind === "relation" }));
  return { seeds, links: sceneLinks, words: wordsOut };
}

/** Where a word floats: across the whole view, at a depth (z, near 0.35 to far 1.1). */
function place(key: string) {
  return { x: unit(key + "x") * 2 - 1, y: unit(key + "y") * 2 - 1, z: 0.35 + unit(key + "z") * 0.75 };
}
