// Shapes of the files written by the pipeline's export-web stage (src/spoken_record/web_export.py).
// The app is generic: everything archive-specific arrives in site.json.

/** Data version this app reads. Must match the export's schema_version. */
export const SCHEMA_VERSION = 2;

/** Entity types are whatever the archive defines. site.json lists them in display order. */
export type EntityType = string;

export interface TypeDisplay {
  type: EntityType;
  label: string;
  plural: string;
  visible_by_default: boolean;
}

export interface TimePreset {
  label: string;
  start: number;
  end: number;
}

export interface Site {
  schema_version: number;
  archive_id: string;
  title: string;
  subtitle: string;
  /** Null when the archive has no such episode grouping. */
  series_label: string | null;
  era_label: string | null;
  entity_types: TypeDisplay[];
  /** The type whose lifespans drive the lived filter and timeline. null turns both off. */
  lifespan_type: EntityType | null;
  lived_presets: TimePreset[];
  search_placeholder: string;
  /** The Discover views' names in this archive's terms (web.json site.view_labels), when given. */
  view_labels?: Partial<Record<string, string>>;
  /** Detail level the whole map opens at, 0 to 1 in steps of 0.1 (strength.ts): step 0 specific
   *  named relations, step 1 adds "view on", later steps add "discussed together". */
  co_discussed_level?: number;
  /** Detail level a selected item or a new exploration starts at. */
  co_discussed_item_level?: number;
  /** Headings that group the named relations of a topic, in this order. */
  relation_groups?: string[];
  /** Which "discussed together" pairs normal exploration may draw (contextual.py, strength.ts
   *  `qualify`). Older exports lack it: the app then uses the same defaults. */
  contextual?: ContextualPolicy;
}

export interface ContextualPolicy {
  version: string;
  /** The largest sentence gap that counts as near: 0 one sentence, 1 adjacent sentences too. */
  near_gap: number;
  /** From how many shared passages a pair that is never near counts as repeated. */
  repeated_passages: number;
  /** Whether the weak pairs are drawn from the start. */
  include_weak: boolean;
}

/** What a "discussed together" pair's evidence is in the passages in view (strength.ts, `qualify`):
 *  named in one sentence, in adjacent ones, in several passages but never near, once and sentences
 *  apart, or once with no sentence gaps in the data (older exports). */
export type ContextClass = "close" | "adjacent" | "repeated" | "unknown" | "weak";

export interface Episode {
  id: string;
  code: string;
  title: string;
  date: string | null;
  series: string | null;
  era: string | null;
  audio_url: string | null;
  source_url: string | null;
  passage_count: number;
}

export interface Passage {
  id: string;
  episode_id: string;
  index: number;
  start_s: number | null;
  end_s: number | null;
  word_count: number;
  text?: string;
  /** The transcript segments: character range in the text (can reach past either end) and times. */
  timing?: [number, number, number, number][];
}

export interface Occurrence {
  passage_id: string;
  start: number;
  end: number;
}

/** Widest plausible lifespan from Wikidata. Negative years are BCE. */
export interface Life {
  start: number | null;
  /** Null when the person is living or the end is unknown. */
  end: number | null;
  living: boolean;
  approximate: boolean;
  /** "floruit" means only active years are known. */
  basis: "birth_death" | "floruit" | "mixed";
}

export interface Entity {
  id: string;
  label: string;
  type: EntityType;
  aliases: string[];
  qid: string | null;
  /** "withheld": the name is used as an example of something else (role), so its link is not shown. */
  link_status: "not_attempted" | "linked" | "nil" | "ambiguous" | "withheld";
  mention_count: number;
  episode_ids: string[];
  resolution_status: string;
  occurrences: Occurrence[];
  /** Present only when the enrichment stage found dates. */
  life?: Life;
  /** Wikidata image of the item, hosted on Wikimedia Commons. */
  image?: CommonsImage;
  /** A general word ("philosopher") rather than a name. It has no edges in the graph. */
  generic?: boolean;
  /** The podcast uses the name for an example of something else ("a giraffe such as Hiawatha"),
   *  read from the sentences by a rule (roles.py); not reviewed. */
  role?: { kind: "example"; noun: string; evidence: string[] };
  /** Marked for a human look (identity_review.py): why, its place in the review order, and whether the views leave it out. */
  review?: { reasons: string[]; priority: number; exclude_from_views: boolean };
}

export interface CommonsImage {
  file: string;
  /** 250 px wide thumbnail. */
  thumb: string;
  original: string;
  /** File page with author and licence. */
  page: string;
}

export interface RelationEdge {
  id: string;
  kind: "relation";
  source: string;
  target: string;
  predicate: string;
  label: string;
  /** The relation read from its object ("influenced" for influenced_by). Older exports lack it. */
  inverse_label?: string;
  /** The heading it is listed under, for example "Positions". Without one it is a named relation. */
  group?: string;
  status: "nli_supported" | "unverified";
  confidence: number;
  evidence: string[];
  /** Set by the app on a "view on" drawn below step 1 only so that a topic is not alone (strength.ts, `anchors`). */
  anchor?: boolean;
  /** Its evidence passages in view, set by the app when it picks the links (filters.ts, `linksInView`). */
  count?: number;
  /** What the relation rests on, each part apart (web_export.support). The two scores are model
   *  outputs, not probabilities, and the app does not show them as such. Older exports lack it. */
  support?: { passages: number; episodes: number; named_passages: number; contradicted: number;
    entailment: number | null; reverse_entailment: number | null; proposal: number | null };
  /** Where exactly each passage says it: the sentence and the two names (and a pronoun's name), as
   *  ranges of the passage text, one per sentence. Exports before the discourse step lack it. */
  quotes?: EvidenceQuote[];
  /** A relation between two ideas read from claims the podcast attributes (web_export.claim_edges).
   *  The views do not use it. */
  experimental?: boolean;
  /** Whose claims it comes from. */
  attributed_to?: string[];
  /** One of them is the narrator's own. */
  narrator?: boolean;
}

export interface EvidenceQuote {
  passage_id: string;
  sentence: [number, number] | null;
  ends: [number, number][];
  time?: [number, number];
}

/** A bounded claim the podcast attributes (claims.json, web_export.claim_rows). */
export interface Claim {
  id: string;
  family: "attributed_causation" | "necessary_condition" | "proposition_stance";
  form: string;
  /** The topic it is attributed to; null for the narrator's own. */
  source: string | null;
  narrator: boolean;
  stance: "holds" | "does_not_hold" | "agrees" | "disagrees" | "accepts" | "rejects";
  other: string | null;
  passage_id: string;
  sentence: [number, number] | null;
  proposition: string;
  proposition_span: [number, number] | null;
  slots: Record<string, { text: string; span: [number, number] | null; entities: string[] }>;
  polarity: string;
  qualifications: string[];
  concept_relation: string | null;
}

export interface CoEdge {
  id: string;
  kind: "co_discussed";
  source: string;
  target: string;
  count: number;
  pmi: number;
  evidence: string[];
  /** Passages naming both in how many episodes, from the pipeline (supplementary evidence). */
  episodes?: number;
  /** Association from the whole archive, from the pipeline (cosine x ln(1 + count)). */
  score?: number;
  /** Weight from the passages in view, set by the app when it picks the links (strength.ts). */
  weight?: number;
  /** Per evidence passage, aligned with `evidence`: how many sentences lie between the closest two
   *  mentions, 0 one sentence, 1 adjacent, 2 further, null when the passage has no sentence
   *  boundaries (from the pipeline). Missing in older data. */
  gaps?: (number | null)[];
  /** The closest of `gaps` in the passages in view, set by the app when it picks the links. */
  gap?: number;
  /** The episodes of the passages in view and what kind of evidence they give, set by the app. */
  episodesInView?: number;
  evidenceClass?: ContextClass;
}

export type Edge = RelationEdge | CoEdge;

export interface Related {
  source: string;
  target: string;
  score: number;
  rank: number;
  shared_entity_ids: string[];
}

export interface Summary {
  episodes: number;
  passages: number;
  entities: number;
  relation_edges: number;
  co_discussed_edges: number;
  /** Of those, by evidence across the whole archive, and how many normal exploration may draw. */
  co_discussed_classes?: Record<ContextClass, number>;
  co_discussed_eligible?: number;
  related_passages: number;
  relation_status: "nli_supported" | "unverified" | "none";
  discovery_method: string | null;
  lifespans: "not_enriched" | "enriched";
  dated_entities?: number;
}

export interface Dataset {
  site: Site;
  episodes: Episode[];
  passages: Passage[];
  entities: Entity[];
  edges: Edge[];
  related: Related[];
  summary: Summary;
  /** Exports with the discourse step only. */
  claims?: Claim[];
}

/** Lookup tables built once after loading. */
export interface Index {
  site: Site;
  episode: Map<string, Episode>;
  passage: Map<string, Passage>;
  entity: Map<string, Entity>;
  /** Distinct passages per entity. */
  entityPassages: Map<string, Set<string>>;
  /** Entities mentioned per passage. */
  passageEntities: Map<string, Set<string>>;
  /** Visible-or-not edges touching each entity. */
  edgesOf: Map<string, Edge[]>;
  /** How much one shared passage counts for each pair named in it (strength.ts). */
  passageWeight: Map<string, number>;
}
