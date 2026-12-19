// The research layer attached to the app. It only reads the app's state (state.svelte.ts, the audio
// player) and never changes it, so the exploration works the same with research switched off, and
// the core code knows nothing of it. Everything here waits for a running session, which needs a
// configuration that enables it and the participant's confirmation (Feedback.svelte).
//
// Cost while running: a handful of reactive reads per state change, a throttled flag on input, a
// checkpoint every 10 s and one request per flush_seconds. No work during zoom, pan or animation.

import { app } from "../state.svelte.ts";
import { player } from "../player.svelte.ts";
import { activeFilterCount } from "../filters.ts";
import { canStartSession, loadResearchConfig, parseConfig, researchVisible, surveyUrl, type ResearchConfig } from "./config.ts";
import { browserStore, httpSend, memoryStore } from "./outbox.ts";
import { Tracker } from "./session.ts";
import { screenOf } from "./screens.ts";
import { httpPost, makeEntry, sendFeedback, type Draft } from "./feedback.ts";
import type { EventName, ResearchEvent } from "./schema.ts";
import { ReminderClock } from "./reminder.ts";

export const research = $state({
  config: parseConfig(null) as ResearchConfig,
  loaded: false,
  /** The running session, as shown to the participant. */
  session: null as { id: string; participant: string | null; moderated: boolean } | null,
  /** The task the moderator has started, if any. */
  task: null as { id: string; started: number } | null,
  panel: false,
  /** The feedback reminder card (reminder.ts): open, and the minutes explored when it came. */
  reminder: { open: false, minutes: 0 },
});

let tracker: Tracker | null = null;
let stopObserving: (() => void) | null = null;

const sessionStore = () => {
  try { const s = globalThis.sessionStorage; return { get: (k: string) => s.getItem(k), set: (k: string, v: string) => s.setItem(k, v), remove: (k: string) => s.removeItem(k) }; }
  catch { return memoryStore(); }
};

/** The corpus as the research records name it: the archive id and its size, from the export. */
export function corpusId(): string {
  if (!app.ds) return "unknown";
  return `${app.ds.site.archive_id ?? "archive"}:${app.ds.episodes.length}ep:${app.ds.entities.length}items`;
}

export const currentScreen = () => screenOf({ view: app.view, mode: app.mode, path: app.path, selectionKind: app.selection?.kind ?? null,
  threeD: app.ui.threeD, lens: app.lens, hasQuery: !!app.query });

/** After the archive has loaded: reads the deployment's research configuration and continues a
 *  session that a reload interrupted. Without a configuration nothing else happens. */
export async function initResearch() {
  research.config = await loadResearchConfig();
  research.loaded = true;
  const c = research.config;
  startReminder();
  if (!c.telemetry.enabled && !c.feedback.enabled) return;
  // Feedback written earlier that could not be sent yet.
  if (c.feedback.enabled) void sendFeedback(null, httpPost(c.feedback.endpoint), browserStore());
  if (!canStartSession(c)) return;
  tracker = makeTracker(c);
  if (tracker.resume()) attach();
}

function makeTracker(c: ResearchConfig) {
  const store = browserStore() ?? memoryStore();
  return new Tracker(c, {
    store, tabStore: sessionStore(), now: () => performance.now(), wall: () => new Date(),
    send: httpSend(c.telemetry.endpoint), visible: () => document.visibilityState === "visible",
    build: __BUILD__, corpus: corpusId(), width: () => window.innerWidth,
  });
}

export function startSession(p: { participant: string | null; returning: boolean | null; moderated: boolean }) {
  const c = research.config;
  if (!canStartSession(c) || research.session) return;
  tracker ??= makeTracker(c);
  tracker.start(p);
  attach();
}

export async function endSession(reason: "participant" | "moderator") {
  if (research.task) taskEnd("abandoned");
  stopObserving?.(); stopObserving = null;
  await tracker?.end(reason);
  research.session = null;
}

/** Events only flow while telemetry is enabled; a session for linking feedback alone records nothing. */
export function record(name: EventName, data: ResearchEvent["data"] = {}) {
  if (research.config.telemetry.enabled) tracker?.emit(name, data);
}

const itemId = (id: string | null) => (research.config.telemetry.record_item_ids ? id : null);

export function taskStart(id: string) {
  if (research.task) taskEnd("abandoned");
  research.task = { id, started: performance.now() };
  record("task", { task: id, state: "start" });
}
export function taskEnd(outcome: "independent" | "assisted" | "abandoned") {
  if (!research.task) return;
  record("task", { task: research.task.id, state: outcome, duration_ms: Math.round(performance.now() - research.task.started) });
  research.task = null;
}

export async function submitFeedback(d: Draft): Promise<"sent" | "kept" | "invalid"> {
  const c = research.config, s = currentScreen();
  const sel = app.selection;
  const item = sel?.kind === "entity" || sel?.kind === "episode" ? sel.id : null;
  const entry = makeEntry(d, { session_id: c.session.link_feedback ? research.session?.id ?? null : null, study: c.study, cycle: c.cycle,
    screen: s.screen, mode: s.mode, item: itemId(item), build: __BUILD__, corpus: corpusId(), at: new Date() });
  const result = await sendFeedback(entry, httpPost(c.feedback.endpoint), browserStore());
  if (result !== "invalid") clock?.restart();
  if (result !== "invalid") record("feedback_sent", { kinds: d.kinds.join(";"), rated: d.rating !== null, chars: d.text.trim().length });
  return result;
}

export function openSurvey() {
  const url = surveyUrl(research.config, { participant: research.session?.participant, session: research.session?.id });
  if (!url) return;
  record("survey_open");
  clock?.restart();
  research.reminder.open = false;
  window.open(url, "_blank", "noopener");
}

export const showResearch = () => researchVisible(research.config);

let clock: ReminderClock | null = null;

/** Runs the one reminder clock of the visit, fed by the app's state. Nothing runs without a
 *  Feedback button (no research configuration) or with reminder_minutes 0. */
function startReminder() {
  const c = research.config;
  if (clock || !researchVisible(c) || !(c.feedback.reminder_minutes > 0)) return;
  const reminder = new ReminderClock(c.feedback.reminder_minutes * 60_000, {
    now: () => performance.now(),
    setTimer: (fn, ms) => window.setTimeout(fn, ms),
    clearTimer: (t) => window.clearTimeout(t as number),
    store: sessionStore(),
    show: (minutes) => { research.reminder = { open: true, minutes }; },
  });
  clock = reminder;
  const visibility = () => reminder.update({ visible: document.visibilityState === "visible" });
  document.addEventListener("visibilitychange", visibility);
  visibility();
  $effect.root(() => {
    $effect(() => {
      reminder.update({ enabled: true, onMap: app.view === "explore", hasButton: app.view !== "start",
        busy: research.panel || research.reminder.open });
    });
    // Opening the panel is taking part: the next card comes a full interval after it closes.
    $effect(() => { if (research.panel) { research.reminder.open = false; reminder.restart(); } });
  });
}

/** Opens the feedback panel from the reminder card. */
export function answerReminder() {
  research.reminder.open = false;
  research.panel = true;
}
export function dismissReminder() { research.reminder.open = false; }

/** Watches the app while a session runs. */
function attach() {
  if (!tracker?.session || stopObserving) return;
  const t = tracker;
  research.session = { id: t.session!.session_id, participant: t.session!.participant, moderated: t.session!.moderated };
  if (!research.config.telemetry.enabled) return;

  const cleanups: (() => void)[] = [];
  const on = (target: EventTarget, type: string, fn: (e: Event) => void, opts: AddEventListenerOptions = { passive: true, capture: true }) => {
    target.addEventListener(type, fn, opts); cleanups.push(() => target.removeEventListener(type, fn, opts));
  };
  // Input only marks the participant as present; what or where is not recorded. Throttled.
  let lastInput = 0;
  const input = () => { const now = performance.now(); if (now - lastInput > 1000) { lastInput = now; t.input(); } };
  for (const type of ["pointerdown", "keydown", "wheel", "touchstart", "pointermove"]) on(window, type, input);
  on(document, "visibilitychange", () => t.visibility(document.visibilityState === "visible"));
  on(window, "pagehide", () => t.pagehide());
  on(window, "pageshow", (e) => { if ((e as PageTransitionEvent).persisted) t.pageshow(); });
  const tick = window.setInterval(() => t.tick(), 5000);
  const flush = window.setInterval(() => t.flush(), research.config.telemetry.flush_seconds * 1000);
  cleanups.push(() => { clearInterval(tick); clearInterval(flush); });

  const stopEffects = $effect.root(() => {
    // The screen and its mode.
    $effect(() => { const s = currentScreen(); t.screen(s.screen, s.mode); });

    // What was opened. One event per new selection.
    let lastSel = "";
    $effect(() => {
      const sel = app.selection;
      const key = sel ? JSON.stringify(sel.kind === "edge" ? { k: sel.kind, id: sel.edge.id } : sel.kind === "path" ? { k: "path", n: sel.path.nodes } : sel) : "";
      if (!sel || key === lastSel) { lastSel = key; return; }
      lastSel = key;
      if (sel.kind === "entity") record("item_open", { kind: "item", id: itemId(sel.id) });
      else if (sel.kind === "episode") record("item_open", { kind: "episode", id: itemId(sel.id) });
      else if (sel.kind === "pair") record("item_open", { kind: "pair" });
      else if (sel.kind === "edge") record("relation_open", { link: sel.edge.kind, id: itemId(sel.edge.id) });
      else if (sel.kind === "mention") record("relation_open", { link: "mentioned_in" });
      else if (sel.kind === "path") record("connection_open", { found: true, steps: sel.path.nodes.length - 1 });
      else if (sel.kind === "nopath") record("connection_open", { found: false, steps: null });
    });

    // A search: its kind and size, never its text.
    let lastQuery: unknown = null;
    $effect(() => {
      const q = app.query;
      if (!q || q === lastQuery) return;
      const firstOfText = !lastQuery || (lastQuery as { text: string }).text !== q.text;
      lastQuery = q;
      if (firstOfText) record("search", { words: q.text.trim().split(/\s+/).filter(Boolean).length, question: /\?\s*$/.test(q.text) });
    });
    // Leaving the results for what one of them opened.
    $effect(() => { if (app.view !== "results" && app.cameFrom === "results" && app.pageTurns) record("search_open", { to: app.view }); });

    // An exploration growing or shrinking.
    let lastSteps = -1;
    $effect(() => {
      const n = app.mode === "focused" ? app.steps.length : 0;
      if (lastSteps > 0 && n > 0 && n !== lastSteps) record("exploration_grow", { steps: n, delta: n - lastSteps });
      lastSteps = n;
    });

    // Settings: only the value they come to rest at.
    const debounce = (key: string, read: () => string | number | boolean) => {
      let timer = 0, first = true, last: unknown;
      $effect(() => {
        const v = read();
        if (first) { first = false; last = v; return; }
        clearTimeout(timer);
        timer = window.setTimeout(() => { if (v !== last) { last = v; record("setting_change", { setting: key, value: v }); } }, 900);
      });
    };
    debounce("map_level", () => app.filters?.share ?? 0);
    debounce("detail", () => app.detail);
    debounce("filters_active", () => (app.ds && app.filters ? activeFilterCount(app.ds, app.filters) : 0));
    debounce("layout", () => JSON.stringify(app.graph));
    debounce("item_levels", () => app.mapShares.size);

    // Visualisation modes: 2D and 3D, full screen, and the Discover view while staying in Discover.
    // Going to another page is a screen change (screen_visit), not a change of mode.
    let last: { threeD: boolean; full: boolean; lens: string; view: string } | null = null;
    $effect(() => {
      const now = { threeD: app.ui.threeD, full: app.ui.full, lens: app.lens, view: app.view };
      const lensChanged = last && now.view === "discover" && last.view === "discover" && now.lens !== last.lens;
      if (last && (now.threeD !== last.threeD || now.full !== last.full || lensChanged))
        record("mode_change", { three_d: now.threeD, full: now.full, lens: now.view === "discover" ? now.lens : null });
      last = now;
    });

    // Passages and audio.
    $effect(() => { const id = app.reading; if (id) record("passage_open", { id: itemId(id) }); });
    let playingSince = 0;
    $effect(() => {
      const playing = !player.paused;
      t.audio(playing);
      if (playing) { playingSince = performance.now(); record("audio", { state: "play", passage: itemId(player.passageId) }); }
      else if (playingSince) { record("audio", { state: "stop", listened_ms: Math.round(performance.now() - playingSince) }); playingSince = 0; }
    });
  });
  stopObserving = () => { stopEffects(); cleanups.forEach((f) => f()); };
}
