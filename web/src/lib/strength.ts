// Which links are drawn. Four separate questions, answered separately (ARCHITECTURE.md, "Which links are drawn"):
//
// 0. Which "discussed together" pairs may be drawn at all (`qualify`, the same rules as the
//    pipeline's contextual.py, ADR-0021). Inside the filters a pair is close (named in one sentence
//    at least once), adjacent (in adjacent sentences), repeated (never that near, but in two
//    passages or more), or weak: one passage only, several sentences apart. Half the pairs of the
//    HoP archive are weak, and in held-out episodes they are named together again least often of
//    all, at every frequency. Normal exploration leaves them out; "Include weak associations" in the
//    filters brings them back. Nothing is deleted: every pair stays in the data with its passages,
//    and its evidence is counted inside the filters, so a pair repeated across the archive can be
//    weak inside one episode. Data without sentence gaps (older exports) has no weak pairs: a pair
//    named once there is "unknown", not weak, and stays.
// 1. Named relations come first, in two tiers on the same slider. Step 0 draws the specific ones
//    (influenced by, criticized, authored...); step 1 adds "view on", which says only that a thinker
//    spoke about a topic and is by far the most frequent; from step 2 "discussed together" is added.
//    At step 0 a topic without any specific relation keeps its one strongest "view on" (most
//    passages, then the partner named most, then the id), marked `anchor`, so the calm map leaves no
//    topic with a named relation alone: on the HoP map of 150 topics this draws 37 more links and
//    connects 146 topics instead of 109, and 55 of the 56 concepts instead of 20, where step 1
//    draws 396 more. The same holds for one item's own level (shownOf, applyShares).
//    Named relations never use up any item's allowance for "discussed together". A pair that has a
//    named relation is not drawn a second time as "discussed together"; how often they are named
//    together stays in its panel.
// 2. Order. "Discussed together" links are ordered first by how close the two names stand in the
//    passages in view: named in one sentence, then in adjacent sentences, then further apart
//    (the pipeline's sentence gaps, graph.co_occurrence). A passage of some three hundred words can
//    name two people in unrelated places; on the HoP archive this order puts a partner that is
//    named with the item again in the other half of the episodes among its top three 1.6 times as
//    often as the score alone (docs/quality/data-quality-report.md). Within one closeness, by how
//    strongly two items go together, not by how often: score = c / sqrt(f_u x f_v) x ln(1 + c),
//    with c the passages naming both and f the passages naming each (all within the filters). The
//    first factor is the cosine (Salton): a pair whose items are mostly named together scores high,
//    so a hub does not top every list. The second weighs the evidence, so a pair named once does not
//    outrank one named ten times for being rare. Ties, common because most pairs share one passage,
//    go to more shared passages, then to passages with fewer names in them (Newman 2001 weight),
//    then to the id. Data without gaps orders by the score alone, as before. Repeated pairs come
//    after the adjacent ones, and weak pairs, when they are included, after all others.
// 3. How many. An item with d such links shows K(d, t) = ceil((d + 1)^t - 1) of its strongest, with
//    t = (level - 0.1) / 0.9 running from 0 at step 1 to 1 at step 10: one at step 2, all at step 10,
//    about the square root in the middle. The level is a detail
//    level, not a percentage: every step multiplies the count by the same factor, so a hub of 500
//    shows 22 links in the middle and an item of 9 shows 3.
// A link is drawn when it is among the K strongest of either of its two items. So every item with
// links keeps its strongest one, a higher level only adds links (nothing drawn disappears), and the
// result does not depend on the order links are looked at. With the order above, hubs do not fill
// up from small items: those link most strongly to items as specific as themselves.
import type { CoEdge, ContextClass, ContextualPolicy, Edge, Index } from "./types.ts";

/** Version of the rule, the order and the allowance, so a record of a view can say which it used. */
export const SELECTION_VERSION = "near-or-repeated/closest-sentence/cosine-log1p/either-end-log-budget/tiers-specific-anchor-view-co/4";

/** The rule of exports that do not state one (web_models.WebExportConfig.contextual). */
export const DEFAULT_CONTEXTUAL: ContextualPolicy = { version: "near-or-repeated/1", near_gap: 1, repeated_passages: 2, include_weak: false };

/** The sentence gap of a pair not known to be named near each other (graph.FAR). */
export const FAR = 2;

/** The closest sentence gap of a link in the given passages: 0 one sentence, 1 adjacent, FAR
 *  otherwise. A passage whose gap is not known (null) is not near. */
export function closestGap(ed: CoEdge, visible?: Set<string>): number {
  if (!ed.gaps) return FAR;
  let best = FAR;
  ed.evidence.forEach((p, i) => { const g = ed.gaps![i]; if ((!visible || visible.has(p)) && g !== null && g < best) best = g; });
  return best;
}

/** The evidence of a link, closest first: one sentence, adjacent sentences, further apart or not known. */
export function closestFirst(ed: Edge, passages: string[]): string[] {
  if (ed.kind !== "co_discussed" || !ed.gaps) return passages;
  const gap = new Map(ed.evidence.map((p, i) => [p, ed.gaps![i] ?? FAR]));
  return passages.map((p, i) => [p, i] as const).sort((x, y) => (gap.get(x[0]) ?? FAR) - (gap.get(y[0]) ?? FAR) || x[1] - y[1]).map(([p]) => p);
}

/** What a pair's evidence is inside the given passages. Each passage counts once. */
export interface ContextEvidence {
  /** Shared passages, and of them those naming the two in one sentence and in adjacent ones. */
  count: number;
  same: number;
  adjacent: number;
  /** Passages naming the two further apart (a passage without a known gap is in none of the three). */
  far: number;
  /** The closest known sentence gap, null when no passage has one. */
  gap: number | null;
  episodes: number;
  evidenceClass: ContextClass;
}

/** The class of a pair's evidence (see the top of this file, and contextual.py). */
export function qualify(e: { count: number; gap: number | null }, policy: ContextualPolicy = DEFAULT_CONTEXTUAL): ContextClass {
  if (e.gap === 0) return "close";
  if (e.gap !== null && e.gap <= policy.near_gap) return "adjacent";
  if (e.count >= policy.repeated_passages) return "repeated";
  return e.gap === null ? "unknown" : "weak";
}

/** A pair's evidence in the passages in view (all of them without `visible`). */
export function contextOf(ed: CoEdge, episodeOf: (passage: string) => string | undefined, visible?: Set<string>,
                          policy: ContextualPolicy = DEFAULT_CONTEXTUAL): ContextEvidence {
  // Per passage its closest known gap; null when the data has no gaps or the passage none.
  const gapOf = new Map<string, number | null>();
  ed.evidence.forEach((p, i) => {
    if (visible && !visible.has(p)) return;
    const known = [ed.gaps?.[i], gapOf.get(p)].filter((g): g is number => typeof g === "number");
    gapOf.set(p, known.length ? Math.min(...known) : null);
  });
  const gaps = [...gapOf.values()].filter((g): g is number => g !== null);
  const count = gapOf.size, gap = gaps.length ? Math.min(...gaps) : null;
  const episodes = new Set([...gapOf.keys()].map((p) => episodeOf(p) ?? p)).size;
  return { count, same: gaps.filter((g) => g === 0).length, adjacent: gaps.filter((g) => g === 1).length,
    far: gaps.filter((g) => g >= FAR).length, gap, episodes, evidenceClass: qualify({ count, gap }, policy) };
}

/** The pairs normal exploration may draw: all but the weak ones, unless those are asked for too. */
export const eligible = (ed: CoEdge, includeWeak: boolean) => includeWeak || ed.evidenceClass !== "weak";

/** The predicate that only says a thinker spoke about a topic: the second tier. */
export const VIEW_PREDICATE = "view_on";

/** The level of step 1, where "view on" joins the specific relations. */
export const VIEW_LEVEL = 0.1;

/** A named relation of the second tier. */
export const isView = (ed: Edge) => ed.kind === "relation" && ed.predicate === VIEW_PREDICATE;

/** An experimental relation between ideas (claims.py): not an ordinary assertion, so the map draws
 *  it only from the step that draws "view on", and never as an item's anchor. */
export const isExperimental = (ed: Edge) => ed.kind === "relation" && !!ed.experimental;

/** A relation drawn only from step 1 on: "view on", or an experimental one. */
const fromStepOne = (ed: Edge) => isView(ed) || isExperimental(ed);

/** Whether a level draws "view on". */
export const viewsAt = (level: number) => level >= VIEW_LEVEL - 1e-9;

/** The share of the "discussed together" allowance a level gives: 0 up to step 1, 1 at the top. */
export const coLevel = (level: number) => Math.max(0, (level - VIEW_LEVEL) / (1 - VIEW_LEVEL));

/** How much one shared passage counts for each pair of items named in it. */
export function passageWeights(idx: Index, edges: Edge[]): Map<string, number> {
  // Only items that can be "discussed together" count towards how crowded a passage is.
  const partners = new Set<string>();
  for (const ed of edges) if (ed.kind === "co_discussed") partners.add(ed.source).add(ed.target);
  const out = new Map<string, number>();
  for (const [pid, inside] of idx.passageEntities) {
    let n = 0;
    for (const id of inside) if (partners.has(id)) n++;
    if (n > 1) out.set(pid, 1 / (n - 1));
  }
  return out;
}

/** The weight of a link from the passages in view. */
export function linkWeight(ed: CoEdge, visible: Set<string>, weights: Map<string, number>): number {
  let w = 0;
  for (const pid of ed.evidence) if (visible.has(pid)) w += weights.get(pid) ?? 0;
  return w;
}

/** How strongly two items go together: cosine times ln(1 + c). A frequency below c (missing or
 *  stale) is raised to c, so the cosine stays at most 1. */
export function association(c: number, fu: number, fv: number): number {
  if (c <= 0) return 0;
  return (c / Math.sqrt(Math.max(fu, c) * Math.max(fv, c))) * Math.log1p(c);
}

/**
 * The "discussed together" links with their count, closeness, episodes, class, weight and score
 * from the passages in view. `passagesOf` gives the passages naming an item; only those in view count.
 */
export function weighted(links: CoEdge[], visible: Set<string>, weights: Map<string, number>, passagesOf?: Map<string, Set<string>>,
                         episodeOf: (passage: string) => string | undefined = () => undefined,
                         policy: ContextualPolicy = DEFAULT_CONTEXTUAL): CoEdge[] {
  const freq = new Map<string, number>();
  const f = (id: string) => {
    if (!freq.has(id)) { let n = 0; for (const p of passagesOf?.get(id) ?? []) if (visible.has(p)) n++; freq.set(id, n); }
    return freq.get(id)!;
  };
  return links.map((ed) => {
    const c = contextOf(ed, episodeOf, visible, policy);
    return { ...ed, count: c.count, gap: c.gap ?? FAR, episodesInView: c.episodes, evidenceClass: c.evidenceClass,
      weight: linkWeight(ed, visible, weights),
      score: association(c.count, passagesOf ? f(ed.source) : c.count, passagesOf ? f(ed.target) : c.count) };
  }).filter((ed) => ed.count > 0);
}

/** Per item the other items it has a link to. Two links to one partner count once. */
export function partnersOf(links: Edge[]): Map<string, Set<string>> {
  const out = new Map<string, Set<string>>();
  const add = (a: string, b: string) => { if (!out.has(a)) out.set(a, new Set()); out.get(a)!.add(b); };
  for (const ed of links) { add(ed.source, ed.target); add(ed.target, ed.source); }
  return out;
}

/** How many of an item's d "discussed together" links a level allows: ceil((d + 1)^level - 1). */
export function budget(d: number, level: number): number {
  if (d <= 0 || level <= 0) return 0;
  if (level >= 1) return d;
  return Math.min(d, Math.max(0, Math.ceil((d + 1) ** level - 1 - 1e-9)));
}

export const pairKey = (a: string, b: string) => (a < b ? `${a}|${b}` : `${b}|${a}`);

/** The order of the classes: close, adjacent, then repeated (and unknown, which older data cannot tell apart), then weak. */
const TIER: Record<ContextClass, number> = { close: 0, adjacent: 1, repeated: 2, unknown: 2, weak: 3 };
const tierOfLink = (ed: CoEdge) => (ed.evidenceClass ? TIER[ed.evidenceClass] : (ed.gap ?? closestGap(ed)));

/** Strongest first: closest in view, then score, then shared passages, then less crowded passages, then the id. */
export function coOrder(a: CoEdge, b: CoEdge): number {
  return tierOfLink(a) - tierOfLink(b) || (b.score ?? 0) - (a.score ?? 0) || b.count - a.count
    || (b.weight ?? 0) - (a.weight ?? 0) || a.id.localeCompare(b.id);
}

/** The "discussed together" links worth drawing: not those of a pair that has a named relation, of either tier. */
function cooccurrence(links: Edge[]): CoEdge[] {
  const named = new Set(links.filter((ed) => ed.kind === "relation").map((ed) => pairKey(ed.source, ed.target)));
  return links.filter((ed): ed is CoEdge => ed.kind === "co_discussed" && !named.has(pairKey(ed.source, ed.target)));
}

/** Per item the rank (0 = strongest) of each of its "discussed together" links, and how many it has. */
export function localRanks(co: CoEdge[]): Map<string, Map<string, number>> {
  const lists = new Map<string, CoEdge[]>();
  const add = (id: string, ed: CoEdge) => { if (!lists.has(id)) lists.set(id, []); lists.get(id)!.push(ed); };
  for (const ed of co) { add(ed.source, ed); add(ed.target, ed); }
  return new Map([...lists].map(([id, list]) => [id, new Map(list.sort(coOrder).map((ed, i) => [ed.id, i]))]));
}

/** Of two partners linked only by "view on", the stronger: more passages, then named more, then the id.
 *  Both count inside the filters: the passages in view (`count`, set by linksInView) and the
 *  mentions `mentions` gives, so one chosen episode picks its own anchor, not the archive's. */
function strongerView(mentions: (id: string) => number) {
  const evidence = (eds: Edge[]) => Math.max(...eds.map((ed) => (ed.kind === "relation" ? ed.count ?? ed.evidence.length : ed.count)));
  return (x: [string, Edge[]], y: [string, Edge[]]) => evidence(y[1]) - evidence(x[1]) || mentions(y[0]) - mentions(x[0]) || x[0].localeCompare(y[0]);
}

/**
 * The "view on" links that step 0 draws so that a topic without a specific relation is not alone:
 * per such topic the links to its strongest "view on" partner, marked `anchor`.
 */
export function anchors(links: Edge[], mentions: (id: string) => number = () => 0): Edge[] {
  const specific = new Set<string>(), views = new Map<string, Map<string, Edge[]>>();
  for (const ed of links) {
    if (ed.kind !== "relation" || isExperimental(ed)) continue;
    if (!isView(ed)) { specific.add(ed.source); specific.add(ed.target); continue; }
    for (const [id, other] of [[ed.source, ed.target], [ed.target, ed.source]]) {
      if (!views.has(id)) views.set(id, new Map());
      const partners = views.get(id)!;
      if (!partners.has(other)) partners.set(other, []);
      partners.get(other)!.push(ed);
    }
  }
  const chosen = new Map<string, Edge>(), order = strongerView(mentions);
  for (const [id, partners] of views) {
    if (specific.has(id)) continue;
    const [, eds] = [...partners].sort(order)[0];
    for (const ed of eds) chosen.set(ed.id, { ...ed, anchor: true } as Edge);
  }
  return [...chosen.values()];
}

/** The links to draw at this level (see the top of this file). Links must carry their score. */
export function drawnLinks(links: Edge[], level: number, mentions: (id: string) => number = () => 0): Edge[] {
  const co = cooccurrence(links);
  const ranks = localRanks(co);
  const t = coLevel(level), views = viewsAt(level);
  const within = (id: string, ed: CoEdge) => { const r = ranks.get(id)!; return r.get(ed.id)! < budget(r.size, t); };
  return [...links.filter((ed) => ed.kind === "relation" && (views || !fromStepOne(ed))), ...(views ? [] : anchors(links, mentions)),
    ...co.filter((ed) => within(ed.source, ed) || within(ed.target, ed))];
}

/** Per item how many of its links are not drawn. */
export function hiddenLinks(links: Edge[], drawn: Edge[]): Map<string, number> {
  const all = partnersOf(links), shown = partnersOf(drawn);
  return new Map([...all].map(([id, set]) => [id, set.size - (shown.get(id)?.size ?? 0)]));
}

// One item at a time. The level above makes the calm starting picture. Selecting an item gives a
// level for that item alone: its named relations of the tiers that level reaches and its K strongest other partners, and the links
// of all other items stay as they are, so the rest of the graph does not change.

export interface RankedPartner {
  id: string;
  edges: Edge[];
  /** Linked by a named relation: drawn from its tier on, outside the allowance. */
  named: boolean;
  /** Linked only by "view on" or experimental relations: the second tier. */
  view: boolean;
  /** Linked only by experimental relations: after the "view on" ones, never an anchor. */
  experimental?: boolean;
}

const tierOf = (p: RankedPartner) => (!p.named ? 2 : p.view ? 1 : 0);

/** Per item its partners: specific relations first, then "view on" only, then the others strongest first. */
export function rankPartners(links: Edge[], mentions: (id: string) => number = () => 0): Map<string, RankedPartner[]> {
  const relations = new Map<string, Edge[]>(), together = new Map<string, CoEdge>();
  for (const ed of links) {
    const key = pairKey(ed.source, ed.target);
    if (ed.kind === "relation") { if (!relations.has(key)) relations.set(key, []); relations.get(key)!.push(ed); }
    else together.set(key, ed);
  }
  const out = new Map<string, RankedPartner[]>();
  const add = (a: string, p: RankedPartner) => { if (!out.has(a)) out.set(a, []); out.get(a)!.push(p); };
  for (const [key, eds] of relations) {
    const [a, b] = key.split("|"), view = eds.every(fromStepOne), experimental = eds.every(isExperimental);
    add(a, { id: b, edges: eds, named: true, view, experimental }); add(b, { id: a, edges: eds, named: true, view, experimental });
  }
  for (const [key, ed] of together) {
    if (relations.has(key)) continue;
    add(ed.source, { id: ed.target, edges: [ed], named: false, view: false });
    add(ed.target, { id: ed.source, edges: [ed], named: false, view: false });
  }
  // Named partners in the order `anchors` picks the strongest "view on" by, so one item's level 0
  // shows the same anchor as the map.
  const named = strongerView(mentions);
  // Experimental partners come after the "view on" ones of their tier, so they are never the anchor.
  for (const list of out.values()) list.sort((x, y) => tierOf(x) - tierOf(y) || Number(!!x.experimental) - Number(!!y.experimental)
    || (x.named ? named([x.id, x.edges], [y.id, y.edges]) : coOrder(x.edges[0] as CoEdge, y.edges[0] as CoEdge)));
  return out;
}

/**
 * An item that stands alone in an exploration: added to a connection, asked about in a question,
 * or the start of a pair. It brings no partners, not even named relations, until asked; the
 * exploration grows only on request. Level 0, the slider's lowest step, still shows its specific relations.
 */
export const ALONE = -1;

/**
 * How many of an item's ranked partners a level shows: the specific named ones, then the "view on"
 * ones from step 1, then K of the others from step 2. A partner with a specific relation that has
 * "view on" too counts as specific; its "view on" is drawn from step 1 like any other.
 */
export function shownOf(partners: RankedPartner[], level: number): number {
  if (level < 0) return 0;
  const specific = partners.filter((p) => tierOf(p) === 0).length, views = partners.filter((p) => tierOf(p) === 1).length;
  // Step 0: the specific ones, or else the one strongest "view on" (its anchor, see `anchors`), never an experimental one.
  if (!viewsAt(level)) return specific || Math.min(1, partners.filter((p) => tierOf(p) === 1 && !p.experimental).length);
  return specific + views + budget(partners.length - specific - views, coLevel(level));
}

/** One step of the sliders, in hundredths of the level. Double-click and the menu move by the same step. */
export const SHARE_STEP = 10;

/** The step a level stands on, in hundredths. A level between two steps counts as the nearest. */
export const stepOf = (share: number) => Math.round((share * 100) / SHARE_STEP) * SHARE_STEP;

/** The level one step further on, whichever way the current one came about. */
export const nextStep = (share: number) => Math.min(1, (Math.max(0, stepOf(share)) + SHARE_STEP) / 100);

/** How many of n ranked things without tiers (shared topics, an episode's items) a level shows. */
export const portionOf = (level: number, n: number) => budget(n, level);

/**
 * The links to draw once some items have their own level. A link of such an item is drawn only
 * if it is among what that level shows for that item, or for its other end if that has one too.
 * Links between other items stay as they were.
 */
export function applyShares(base: Edge[], ranked: Map<string, RankedPartner[]>, shares: Map<string, number>): Edge[] {
  if (!shares.size) return base;
  const chosen = new Map<string, Edge>();
  for (const [id, share] of shares) {
    const partners = ranked.get(id) ?? [];
    const views = viewsAt(share);
    // Below step 1 a "view on" partner is among those shown only as the item's anchor.
    for (const p of partners.slice(0, shownOf(partners, share)))
      for (const ed of p.edges) if (views || !fromStepOne(ed) || (tierOf(p) === 1 && !p.experimental)) chosen.set(ed.id, views || !fromStepOne(ed) ? ed : { ...ed, anchor: true } as Edge);
  }
  const kept = base.filter((ed) => !shares.has(ed.source) && !shares.has(ed.target));
  return [...kept, ...chosen.values()];
}
