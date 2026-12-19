// The data contracts of the research layer, versioned. Documented in notes/evaluation and in
// ARCHITECTURE.md ("Research instrumentation"). A change of meaning raises SCHEMA_VERSION.
//
// Every event has a purpose stated next to its name. What is never recorded: pointer positions or
// movements, scrolling, keystrokes, the text of a search, the text of a passage, anything about the
// device beyond the window size class, and the IP address (the server does not store it).

export const SCHEMA_VERSION = 1;

/** The event names and why each is collected (the research question or dimension it serves). */
export const EVENT_PURPOSE = {
  session_start: "Session lifecycle: when a participant session begins, its cycle, protocol and build.",
  session_resume: "Session lifecycle: a reload or reopened tab continued the same session (interruptions are data quality).",
  session_end: "Session lifecycle: ended by the participant or moderator, or by closing the page.",
  screen_visit: "Navigation and engagement: one stay on a screen with elapsed, visible, active and audio time.",
  search: "Findability: that a search was made, its kind and the size of the result, not its text.",
  search_open: "Findability: which kind of result was opened from a search.",
  item_open: "Exploration: an item (topic, episode) was opened from any screen.",
  relation_open: "Interpretation of relations: a named relation or a co-occurrence link was opened.",
  exploration_grow: "Curiosity-driven exploration: an exploration gained or lost items.",
  connection_open: "Knowledge discovery: the chain between two topics was asked for.",
  setting_change: "Density control: a slider or a view setting changed (final value only, debounced).",
  mode_change: "Analytical views: the visualisation mode changed (2D and 3D, the Discover view).",
  passage_open: "Source traceability: a transcript passage was opened for reading.",
  audio: "Source traceability: audio started or stopped, with the seconds listened.",
  feedback_sent: "Feedback: a contextual feedback entry was sent from this screen (its content is stored separately).",
  survey_open: "Questionnaire: the formal evaluation was opened.",
  task: "Structured tasks: started, completed independently or with help, or abandoned (moderator).",
} as const;

export type EventName = keyof typeof EVENT_PURPOSE;
export const EVENT_NAMES = Object.keys(EVENT_PURPOSE) as EventName[];

/** Where on screen something happened: the app's view and its mode, never a corpus term. */
export interface Screen { screen: string; mode: string | null }

export interface ResearchEvent {
  schema_version: number;
  /** Random id, so a batch sent twice is counted once. */
  event_id: string;
  session_id: string;
  /** The tab, so two open tabs of one session are kept apart. */
  tab_id: string;
  /** Order within the tab, to find gaps (lost events) and to sort events with equal times. */
  seq: number;
  name: EventName;
  /** Wall clock (ISO) and milliseconds since the tab's session began (monotonic). */
  at: string;
  t_ms: number;
  screen: string | null;
  mode: string | null;
  /** Small, typed details of the event; see EVENT_PURPOSE. Only numbers, booleans, short strings or null. */
  data: Record<string, string | number | boolean | null>;
}

export interface ResearchSession {
  schema_version: number;
  session_id: string;
  study: string;
  cycle: string;
  protocol_version: string;
  /** Pseudonymous code, or null. Not anonymous: the researcher keeps the key to names elsewhere. */
  participant: string | null;
  returning: boolean | null;
  moderated: boolean;
  /** The participant confirmed the configured statement at this time. */
  consent_at: string;
  build: string;
  corpus: string;
  started_at: string;
  viewport: "narrow" | "medium" | "wide";
}

export const FEEDBACK_KINDS = ["positive", "discovery", "difficulty", "technical", "suggestion"] as const;
export type FeedbackKind = (typeof FEEDBACK_KINDS)[number];

export interface FeedbackEntry {
  schema_version: number;
  feedback_id: string;
  /** Only if the study links feedback to sessions (config.session.link_feedback). */
  session_id: string | null;
  study: string;
  cycle: string;
  at: string;
  screen: string;
  mode: string | null;
  /** The item on screen, if the study records item ids. */
  item: string | null;
  kinds: FeedbackKind[];
  /** "How useful was this screen for what you were doing?" 1 to 5, or null when not given. */
  rating: number | null;
  text: string;
  build: string;
  corpus: string;
}

/** One stay on a screen. Durations in ms; null means not measured (never "zero"). */
export interface ScreenVisit {
  screen: string;
  mode: string | null;
  entered_t: number;
  elapsed_ms: number | null;
  visible_ms: number | null;
  active_ms: number | null;
  audio_ms: number | null;
  /** How the stay ended: another screen, the page hidden for good, recovered after a crash or
   *  reload (durations up to the last checkpoint), or the session ended. */
  ended: "navigate" | "pagehide" | "recovered" | "session_end";
}

const MAX_TEXT = 4000;
const SAFE_VALUE = (v: unknown) => v === null || typeof v === "boolean" || (typeof v === "number" && Number.isFinite(v))
  || (typeof v === "string" && v.length <= 200);

/** Checks an event before it is queued and again on the server; returns the reason it is refused. */
export function invalidEvent(e: ResearchEvent): string | null {
  if (e.schema_version !== SCHEMA_VERSION) return "schema_version";
  if (!EVENT_NAMES.includes(e.name)) return "name";
  if (!/^[\w-]{8,64}$/.test(e.event_id) || !/^[\w-]{8,64}$/.test(e.session_id) || !/^[\w-]{4,64}$/.test(e.tab_id)) return "id";
  if (!Number.isInteger(e.seq) || e.seq < 0 || !Number.isFinite(e.t_ms) || e.t_ms < 0) return "order";
  if (Number.isNaN(Date.parse(e.at))) return "at";
  const data = e.data ?? {};
  if (typeof data !== "object" || Object.keys(data).length > 16) return "data";
  for (const v of Object.values(data)) if (!SAFE_VALUE(v)) return "data";
  return null;
}

export function invalidFeedback(f: FeedbackEntry): string | null {
  if (f.schema_version !== SCHEMA_VERSION) return "schema_version";
  if (!/^[\w-]{8,64}$/.test(f.feedback_id)) return "id";
  if (!f.kinds.length && !f.text.trim() && f.rating === null) return "empty";
  if (f.kinds.some((k) => !FEEDBACK_KINDS.includes(k))) return "kind";
  if (f.rating !== null && !(Number.isInteger(f.rating) && f.rating >= 1 && f.rating <= 5)) return "rating";
  if (f.text.length > MAX_TEXT) return "text";
  return null;
}

/** A random id; crypto.randomUUID where it exists. */
export function newId(): string {
  const c = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID();
  const bytes = new Uint8Array(16);
  c?.getRandomValues ? c.getRandomValues(bytes) : bytes.forEach((_, i) => (bytes[i] = Math.floor(Math.random() * 256)));
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export const viewportClass = (width: number): ResearchSession["viewport"] => (width < 761 ? "narrow" : width < 1240 ? "medium" : "wide");
