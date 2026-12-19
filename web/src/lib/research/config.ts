// The research configuration of a deployment (web/public/research.json).
//
// Research instrumentation is a layer beside the app, not part of it: the app works the same with
// it switched off, which is the default. Every part has its own switch, so a study can collect
// written feedback without behavioural logging, or link to the questionnaire and nothing else.
// Nothing here names a corpus, a topic or a screen of this thesis: screens are identified by the
// app's own view ids (screens.ts), and tasks come from the study's protocol file.

export const CONFIG_VERSION = 1;

export interface ResearchConfig {
  config_version: number;
  /** A short id of the study and its evaluation cycle, written into every record. */
  study: string;
  cycle: string;
  /** The version of the session protocol (tasks, order, wording) the deployment is used with. */
  protocol_version: string;
  /** The participant-facing text shown before a session starts (participant information summary),
   *  and the statement the participant confirms. Without both, no session can start. */
  consent: { information: string; statement: string };
  /** privacy: one line under the form on how feedback is kept (study text, from the configuration).
   *  reminder_minutes: a card under the Feedback button invites feedback after every this many
   *  minutes of exploration (reminder.ts); 0 switches it off. */
  feedback: { enabled: boolean; endpoint: string; ratings: boolean; privacy: string; reminder_minutes: number };
  telemetry: {
    enabled: boolean;
    endpoint: string;
    /** Seconds without input after which visible time no longer counts as active (engagement.ts). */
    idle_seconds: number;
    /** How often queued events are sent, and the most kept locally if sending fails. */
    flush_seconds: number;
    max_queued: number;
    /** Whether ids of opened items (topics, episodes, passages) are recorded, or only their kind. */
    record_item_ids: boolean;
  };
  survey: {
    /** The questionnaire (LimeSurvey). Empty: no link. Placeholders {participant}, {session},
     *  {cycle} are filled in only if pass_ids is true. */
    url: string;
    pass_ids: boolean;
    /** What the participant reads before opening it: a sentence, then short points (time, what it
     *  asks about, where answers are kept). Study text, so it lives in the configuration. */
    intro: string;
    points: string[];
  };
  session: {
    /** Ask for a pseudonymous participant code (P01 ...). Never a name. */
    participant_code: boolean;
    /** A session interrupted by a reload or a closed tab is resumed within this many minutes. */
    resume_minutes: number;
    /** Feedback carries the session id (and so the participant code) only if this is true. */
    link_feedback: boolean;
  };
  /** Tasks of a moderated session, from the protocol. The moderator starts and ends them. */
  tasks: { id: string; label: string }[];
}

export const DEFAULT_CONFIG: ResearchConfig = {
  config_version: CONFIG_VERSION,
  study: "",
  cycle: "",
  protocol_version: "",
  consent: { information: "", statement: "" },
  feedback: { enabled: false, endpoint: "api/research/feedback", ratings: true, privacy: "", reminder_minutes: 5 },
  telemetry: { enabled: false, endpoint: "api/research/events", idle_seconds: 90, flush_seconds: 30, max_queued: 2000, record_item_ids: true },
  survey: { url: "", pass_ids: false, intro: "", points: [] },
  session: { participant_code: true, resume_minutes: 30, link_feedback: false },
  tasks: [],
};

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** Takes the known keys of a parsed file with the right types and keeps the default for the rest,
 *  so a typo or a missing file never switches anything on. */
export function parseConfig(raw: unknown): ResearchConfig {
  const pick = <T extends Record<string, unknown>>(base: T, given: unknown): T => {
    if (!isObject(given)) return { ...base };
    const out: Record<string, unknown> = { ...base };
    for (const [k, v] of Object.entries(base)) {
      const g = given[k];
      if (g === undefined) continue;
      if (isObject(v)) out[k] = pick(v as Record<string, unknown>, g);
      else if (Array.isArray(v)) out[k] = Array.isArray(g) ? g : v;
      else if (typeof g === typeof v) out[k] = g;
    }
    return out as T;
  };
  const c = pick(DEFAULT_CONFIG as unknown as Record<string, unknown>, raw) as unknown as ResearchConfig;
  c.survey.points = c.survey.points.filter((p): p is string => typeof p === "string" && p.trim().length > 0).map((p) => p.slice(0, 240)).slice(0, 8);
  c.survey.intro = c.survey.intro.slice(0, 400);
  c.feedback.privacy = c.feedback.privacy.slice(0, 300);
  c.feedback.reminder_minutes = Number.isFinite(c.feedback.reminder_minutes) ? Math.min(120, Math.max(0, c.feedback.reminder_minutes)) : 5;
  c.tasks = c.tasks.filter((t) => isObject(t) && typeof t.id === "string" && typeof t.label === "string").map((t) => ({ id: t.id, label: t.label }));
  c.telemetry.idle_seconds = Math.min(600, Math.max(15, c.telemetry.idle_seconds));
  c.telemetry.flush_seconds = Math.min(300, Math.max(5, c.telemetry.flush_seconds));
  c.telemetry.max_queued = Math.min(20000, Math.max(100, c.telemetry.max_queued));
  return c;
}

/** A session can start only when the study is named and the participant information is given. */
export const canStartSession = (c: ResearchConfig) =>
  (c.telemetry.enabled || (c.feedback.enabled && c.session.link_feedback)) && !!c.study && !!c.cycle && !!c.consent.information && !!c.consent.statement;

/** Anything participant-facing at all: otherwise the app shows no trace of research. */
export const researchVisible = (c: ResearchConfig) => c.feedback.enabled || !!c.survey.url || canStartSession(c);

/** The questionnaire address, with the ids filled in only where the study allows it. */
export function surveyUrl(c: ResearchConfig, ids: { participant?: string | null; session?: string | null }): string | null {
  if (!c.survey.url) return null;
  const fill = (v: string | null | undefined) => (c.survey.pass_ids && v ? encodeURIComponent(v) : "");
  return c.survey.url.replaceAll("{participant}", fill(ids.participant)).replaceAll("{session}", fill(ids.session)).replaceAll("{cycle}", fill(c.cycle));
}

export async function loadResearchConfig(fetcher: typeof fetch = fetch): Promise<ResearchConfig> {
  try {
    const res = await fetcher("research.json", { cache: "no-store" });
    return res.ok ? parseConfig(await res.json()) : parseConfig(null);
  } catch {
    return parseConfig(null);
  }
}
