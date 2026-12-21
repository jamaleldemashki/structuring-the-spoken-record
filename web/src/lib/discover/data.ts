// The analytical views' data, as the pipeline writes it (src/spoken_record/views/). The app only
// draws these results: every number here was computed in the build, from the archive, with the
// settings in config/views.*.json. Each view's file is fetched the first time the view is opened.
import { dataBase } from "../data.ts";
import { currentStances } from "./table.ts";

export type Lens = "atlas" | "centuries" | "genealogy" | "fingerprints" | "time" | "table";
export const LENSES: { id: Lens; label: string; file: string }[] = [
  { id: "atlas", label: "Atlas", file: "atlas" },
  { id: "centuries", label: "Across centuries", file: "centuries" },
  { id: "genealogy", label: "Genealogy", file: "genealogy" },
  { id: "fingerprints", label: "Fingerprints", file: "fingerprints" },
  { id: "time", label: "Concepts in time", file: "concepts-in-time" },
  { id: "table", label: "Philosophers' Table", file: "table" },
];

export interface Centuries {
  people: { id: string; start: number | null; end: number | null; approximate: boolean; middle: number }[];
  together: { a: string; b: string; n: number; pmi: number; evidence: string[] }[];
  said: { a: string; b: string; predicate: string; label: string; kind: "said" | "against"; evidence: string[] }[];
  undated: number;
  settings: { min_shared_passages: number; against: string[] };
}

export interface Genealogy {
  /** `checked`: both lifetimes known; `flags`: how the lifetimes contradict the line (views/genealogy.py). Older exports lack both. */
  lines: { later: string; earlier: string; subject: string; predicate: string; label: string; kind: "builds_on" | "against"; evidence: string[];
    checked?: boolean; flags?: ("born_after_death" | "order_reversed" | "no_overlap")[] }[];
  people: { id: string; middle: number | null }[];
  settings: { builds_on: string[]; against: string[]; contemporary?: string[]; reversed_margin?: number };
  checks?: { lines: number; checked: number; flagged: number };
}

/** `archive` and `episodes` are null where the area has no share at all to compare with (exports from 2026-12-19). */
export interface AreaProfile { archive: number | null; episodes: number | null; weight: number; passages: number; concepts: [string, number][]; evidence: string[] }
export interface Fingerprints {
  taxonomy: string;
  areas: { key: string; label: string; terms: string[]; archive: number }[];
  concepts: Record<string, { area: string | null; rule: "named" | "tradition" | "meaning" | "unsure" }>;
  people: Record<string, { passages: number; areas: AreaProfile[] }>;
  mentions_by_rule: Record<string, number>;
  passages_with_area: number;
  passages: number;
  settings: { margin: number; alpha: number; min_mentions: number; min_passages: number; archive_share: number; thin_passages: number };
}

/** q and control_q: Benjamini-Hochberg over all tests of the view; blocks: the episodes the permutation moves (views/history.py). Older exports lack them. */
export interface PeriodTest { a: number; b: number; sentences_a: number; sentences_b: number; distance: number; p: number; control: number | null; shared_episodes: number;
  q?: number; control_q?: number | null; blocks_a?: number; blocks_b?: number }
export interface ConceptsInTime {
  periods: { key: string; label: string; start: number; end: number }[];
  /** passage id: [episode, weight by period, concepts, dated people, schools] */
  passages: Record<string, [string, Record<string, number>, string[], string[], string[]]>;
  concepts: Record<string, { area: string | null; dated_passages: number; passages: number;
    typical: Record<string, { passage: string; start: number; end: number; sentences: number; episodes: number }>; tests: PeriodTest[] }>;
  people_period: Record<string, number | null>;
  undated: number;
  area_labels: Record<string, string>;
  settings: { min_dated_passages: number; min_sentences: number; few_passages: number; permutations: number; controls: number;
    permutation_unit?: "episode" | "sentence"; adjustment?: string; tests?: number };
}

export type MarkKind = "c" | "p" | "s" | "w";
export interface AtlasNode {
  id: string; kind: MarkKind; x: number; y: number; passages: number; region: number;
  membership: Record<string, number>; area?: string | null; kept?: number;
  /** concept, likeness, name likeness, context likeness, passages together */
  near?: [string, number, number, number, number][];
  anchors?: [string, number][];
  periods: number[]; schools: string[]; evidence: string[];
  stability: number; participation: number; beyond: number; betweenness_rank: number | null; broad: boolean; degree: number;
  sides: [number, number][];
}
/** a, b (node indexes), passages together, PMI, episodes, evidence, stated [subject, predicate, evidence] */
export type AtlasEdge = [number, number, number, number, number, string[], [string, string, string[]][]];
export interface Atlas {
  nodes: AtlasNode[];
  regions: { name: string; landmarks: string[]; size: number; areas: Record<string, number>; x: number; y: number; cohesion: number }[];
  subregions: { region: number; name: string; x: number; y: number; size: number; members: string[] }[];
  area_labels: Record<string, string>;
  edges: AtlasEdge[];
  bridges: string[];
  groups: { id: string; members: string[] }[];
  link_ratio: Record<string, number>;
  configurations: number; top: number; min_passages: number; kept: number; neighbours: number; resolution: number; unplaced: number;
  /** Neighbourhood preservation of the layout (views/atlas.py, preservation). Older exports lack it. */
  preservation?: { k: number; trustworthiness: number | null; continuity: number | null; by_chance: number | null };
  overlap_configurations: number; overlap_betweenness: number | null;
  /** How betweenness was computed (views/centrality.py); missing in data from before 2026-12-19. */
  betweenness?: { method: "exact" | "sampled" | "off"; algorithm?: string; samples?: number; seed?: number };
  connect: { strong_link: number; max_steps: number; hub_penalty: number; alternatives: number };
  periods: string[];
}

export type Stance = "supportive" | "critical" | "mixed" | "introduced" | "unspecified" | "undetermined";
/** One thinker at a concept's table (views/table.py): passages naming both or stating a relation,
 *  the stance read from stated relations only, those relations, and the passages naming both. */
export interface TableSeat {
  id: string; passages: number; episodes: number; stance: Stance;
  stated: { subject: string; predicate: string; label: string; evidence: string[] }[];
  evidence: string[];
}
export interface TableConcept { id: string; passages: number; candidates: number; positions: number; seats: TableSeat[]; guests: TableSeat[] }
export interface PhilosophersTable {
  default: string | null;
  concepts: TableConcept[];
  stances: Stance[];
  eligible: number;
  settings: { seats: number; min_shared_passages: number; supportive: string[]; critical: string[]; introduced?: string[];
    unspecified?: string[]; /** Exports before 2026-12. */ neutral?: string[]; against?: string[];
    require_link: boolean; require_lifetime: boolean; exclude_living: boolean; statuses: string[]; min_concept_passages: number };
}

export interface LensData { atlas: Atlas; centuries: Centuries; genealogy: Genealogy; fingerprints: Fingerprints; time: ConceptsInTime; table: PhilosophersTable }

const loading = new Map<Lens, Promise<unknown>>();

/** What the archive supports (capabilities.py): each view available or not, with the reason. */
export interface Capabilities {
  version: string;
  views: Record<string, { available: boolean; reason?: string }>;
  features: Record<string, { available: boolean; count?: number; of?: number; basis?: "sentence_gaps" | "legacy_export" | "no_pairs"; pairs?: number; without_gaps?: number; unknown?: number }>;
}

let capabilities: Promise<Capabilities | null> | null = null;

/** The capability manifest, or null for an export made before it existed (then every view is shown). */
export function loadCapabilities(): Promise<Capabilities | null> {
  capabilities ??= fetch(`${dataBase()}/capabilities.json`).then(async (r) => {
    if (!r.ok) return null;
    const text = await r.text();
    return /^\s*</.test(text) ? null : (JSON.parse(text) as Capabilities);
  }).catch(() => null);
  return capabilities;
}

/** A view's name: the archive's own (site.json view_labels) or the app's. */
export const lensLabel = (lens: { id: Lens; label: string }, names?: Partial<Record<string, string>>) => names?.[lens.id] ?? lens.label;

/** The views to offer: those the manifest marks available, or all of them without a manifest. */
export const offered = (caps: Capabilities | null) => (caps ? LENSES.filter((l) => caps.views[l.file]?.available) : LENSES);

/** The views the archive does not allow, with why. */
export const withheld = (caps: Capabilities | null) =>
  caps ? LENSES.filter((l) => !caps.views[l.file]?.available).map((l) => ({ ...l, reason: caps.views[l.file]?.reason ?? "not computed for this export" })) : [];

/** A view's data, fetched once. Missing data is an error the view shows, not an empty picture. */
export function loadLens<L extends Lens>(lens: L): Promise<LensData[L]> {
  if (!loading.has(lens)) {
    const file = LENSES.find((l) => l.id === lens)!.file;
    const missing = (why: string) => new Error(`${file}.json is missing (${why}). Run "spoken-record views" for this export and sync its data.`);
    const request = fetch(`${dataBase()}/${file}.json`).then(async (r) => {
      if (!r.ok) throw missing(String(r.status));
      // A server that answers a missing file with the app's page (a single-page fallback) gives HTML.
      const text = await r.text();
      if (/^\s*</.test(text)) throw missing("the server sent a page instead");
      const data = JSON.parse(text);
      // A view the archive does not allow carries the reason instead of a result (views/common.py).
      if (data.unavailable) throw new Error(`This view is not available for this archive: ${data.unavailable.reason}.`);
      return lens === "table" ? currentStances(data) : data;
    });
    // A failed load is not kept, so the view can try again once the file is there.
    request.catch(() => loading.delete(lens));
    loading.set(lens, request);
  }
  return loading.get(lens) as Promise<LensData[L]>;
}

export const isLens = (s: string | undefined): s is Lens => LENSES.some((l) => l.id === s);
