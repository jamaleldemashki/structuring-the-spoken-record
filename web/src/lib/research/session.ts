// A research session: from the participant's confirmation to its end, with every event it
// produces. Plain TypeScript with the clock, storage and network passed in, so it is tested with
// synthetic sessions (research.test.ts) and wired to the app separately (tracker.svelte.ts).
//
// Lifecycle and its edge cases:
// - A session starts only through start(), after the participant has confirmed the configured
//   statement. Nothing is recorded before.
// - It is kept in local storage. A reload, or the tab reopened within config.session.resume_minutes,
//   continues it (session_resume, with the length of the gap). Later, it is over.
// - Every tab has its own id, sequence numbers, outbox and checkpoint, so two tabs of one session
//   never overwrite each other. Visible time is per tab: a hidden tab adds none.
// - The current stay on a screen is checkpointed every few seconds. If a tab dies, the stay is
//   reported up to its last checkpoint by the next start of that session (ended: "recovered").
// - When the page is hidden for good (pagehide), the stay ends and the outbox is sent with
//   sendBeacon. If the page comes back (bfcache), the screen is entered again.

import type { ResearchConfig } from "./config.ts";
import { ScreenClock, recoveredVisit, type Checkpoint } from "./engagement.ts";
import { Outbox, type Send, type Store } from "./outbox.ts";
import { invalidEvent, newId, SCHEMA_VERSION, viewportClass, type EventName, type ResearchEvent, type ResearchSession, type ScreenVisit } from "./schema.ts";

export interface Deps {
  store: Store;
  /** Per-tab storage (sessionStorage); survives a reload of the same tab. */
  tabStore: Store;
  now: () => number;
  wall: () => Date;
  send: Send;
  visible: () => boolean;
  build: string;
  corpus: string;
  width: () => number;
  id?: () => string;
}

const SESSION_KEY = "research.session";
const CHECKPOINT_MS = 10000;

interface Stored { session: ResearchSession; lastSeen: number; tabs: Record<string, number> }

export class Tracker {
  session: ResearchSession | null = null;
  #tab = "";
  #seq = 0;
  #t0 = 0;
  #clock: ScreenClock;
  #outbox: Outbox | null = null;
  #screen: { screen: string | null; mode: string | null } = { screen: null, mode: null };
  #lastCheckpoint = -Infinity;
  #id: () => string;

  private config: ResearchConfig;
  private deps: Deps;

  constructor(config: ResearchConfig, deps: Deps) {
    this.config = config; this.deps = deps;
    this.#clock = new ScreenClock(config.telemetry.idle_seconds * 1000, deps.visible());
    this.#id = deps.id ?? newId;
  }

  get active() { return !!this.session; }
  get queued() { return this.#outbox?.size ?? 0; }

  #read(): Stored | null {
    try { const s = this.deps.store.get(SESSION_KEY); return s ? (JSON.parse(s) as Stored) : null; } catch { return null; }
  }
  #write(s: Stored | null) {
    try { s ? this.deps.store.set(SESSION_KEY, JSON.stringify(s)) : this.deps.store.remove(SESSION_KEY); } catch { /* storage unavailable */ }
  }

  #attachTab(sessionId: string) {
    const savedTab = this.deps.tabStore.get("research.tab");
    const sameSession = savedTab && this.deps.tabStore.get("research.tab.session") === sessionId;
    this.#tab = sameSession ? savedTab! : this.#id().slice(0, 12);
    this.#seq = sameSession ? Number(this.deps.tabStore.get("research.tab.seq") ?? 0) : 0;
    this.deps.tabStore.set("research.tab", this.#tab);
    this.deps.tabStore.set("research.tab.session", sessionId);
    this.#t0 = this.deps.now();
    this.#outbox = new Outbox(this.deps.store, sessionId, this.#tab, this.config.telemetry.max_queued, this.deps.send, this.#id);
  }

  start(p: { participant: string | null; returning: boolean | null; moderated: boolean }): ResearchSession {
    if (this.session) return this.session;
    const c = this.config, wall = this.deps.wall().toISOString();
    const session: ResearchSession = {
      schema_version: SCHEMA_VERSION, session_id: this.#id(), study: c.study, cycle: c.cycle, protocol_version: c.protocol_version,
      participant: p.participant?.trim() || null, returning: p.returning, moderated: p.moderated, consent_at: wall,
      build: this.deps.build, corpus: this.deps.corpus, started_at: wall, viewport: viewportClass(this.deps.width()),
    };
    this.session = session;
    this.#attachTab(session.session_id);
    this.#write({ session, lastSeen: this.deps.wall().getTime(), tabs: { [this.#tab]: this.deps.wall().getTime() } });
    this.emit("session_start", { ...flat(session) });
    return session;
  }

  /** On page load: continues a session of this browser that is recent enough; reports what other
   *  tabs left behind. Returns whether a session is running. */
  resume(): boolean {
    const stored = this.#read();
    if (!stored) return false;
    const nowWall = this.deps.wall().getTime(), gap = nowWall - stored.lastSeen;
    if (gap > this.config.session.resume_minutes * 60000 || stored.session.study !== this.config.study || stored.session.cycle !== this.config.cycle) {
      // Over: its tabs' leftovers are still sent, then it is forgotten.
      for (const tab of Object.keys(stored.tabs ?? {})) this.#recoverTab(stored.session.session_id, tab, true);
      this.#write(null);
      return false;
    }
    this.session = stored.session;
    this.#attachTab(stored.session.session_id);
    // This tab's own stay from before the reload, then other tabs that have gone quiet.
    for (const [tab, seen] of Object.entries(stored.tabs ?? {})) {
      if (tab === this.#tab || nowWall - seen > 3 * CHECKPOINT_MS) this.#recoverTab(stored.session.session_id, tab, tab !== this.#tab);
    }
    stored.tabs = { ...Object.fromEntries(Object.entries(stored.tabs ?? {}).filter(([, seen]) => nowWall - seen <= 3 * CHECKPOINT_MS)), [this.#tab]: nowWall };
    stored.lastSeen = nowWall;
    this.#write(stored);
    this.emit("session_resume", { gap_ms: Math.round(gap) });
    return true;
  }

  #recoverTab(sessionId: string, tab: string, other: boolean) {
    const key = `research.visit.${sessionId}.${tab}`;
    const raw = this.deps.store.get(key);
    if (raw) {
      try {
        const c = JSON.parse(raw) as Checkpoint;
        const visit = recoveredVisit(c);
        if (other) {
          // Sent through that tab's own outbox, under its own id.
          const box = new Outbox(this.deps.store, sessionId, tab, this.config.telemetry.max_queued, this.deps.send, this.#id);
          // Its sequence numbers are unknown here; ended "recovered" marks it, seq 0 keeps it valid.
          box.add(this.#event("screen_visit", visitData(visit), visit.screen, visit.mode, tab, 0));
          void box.flush();
        } else this.emit("screen_visit", visitData(visit), visit.screen, visit.mode);
      } catch { /* unreadable checkpoint: nothing to report */ }
      this.deps.store.remove(key);
    } else if (other) void new Outbox(this.deps.store, sessionId, tab, this.config.telemetry.max_queued, this.deps.send, this.#id).flush();
  }

  #event(name: EventName, data: ResearchEvent["data"], screen: string | null, mode: string | null, tab = this.#tab, seq?: number): ResearchEvent {
    return { schema_version: SCHEMA_VERSION, event_id: this.#id(), session_id: this.session!.session_id, tab_id: tab,
      seq: seq ?? this.#seq++, name, at: this.deps.wall().toISOString(), t_ms: Math.round(this.deps.now() - this.#t0), screen, mode, data };
  }

  emit(name: EventName, data: ResearchEvent["data"] = {}, screen = this.#screen.screen, mode = this.#screen.mode) {
    if (!this.session || !this.#outbox) return;
    const e = this.#event(name, data, screen, mode);
    if (invalidEvent(e)) return;
    this.#outbox.add(e);
    this.deps.tabStore.set("research.tab.seq", String(this.#seq));
  }

  /** The screen changed. The stay that ended is recorded with its times. */
  screen(screen: string, mode: string | null) {
    if (!this.session) return;
    if (screen === this.#screen.screen && mode === this.#screen.mode) return;
    const ended = this.#clock.enter(screen, mode, this.deps.now());
    const before = this.#screen;
    this.#screen = { screen, mode };
    if (ended) this.emit("screen_visit", visitData(ended), before.screen, before.mode);
    this.#checkpoint(true);
  }

  input() { if (this.session) this.#clock.input(this.deps.now()); }
  visibility(visible: boolean) { if (this.session) { this.#clock.visibility(visible, this.deps.now()); this.#checkpoint(true); } }
  audio(playing: boolean) { if (this.session) this.#clock.audio(playing, this.deps.now()); }

  /** Called on a timer: the checkpoint and the heartbeat that keep the session resumable. */
  tick() { if (this.session) this.#checkpoint(false); }

  /** Sends what is queued (on its own, slower timer: config.telemetry.flush_seconds). */
  flush() { if (this.session) void this.#outbox?.flush(); }

  #checkpoint(force: boolean) {
    const now = this.deps.now();
    if (!force && now - this.#lastCheckpoint < CHECKPOINT_MS) return;
    this.#lastCheckpoint = now;
    const c = this.#clock.checkpoint(now), key = `research.visit.${this.session!.session_id}.${this.#tab}`;
    try { c ? this.deps.store.set(key, JSON.stringify(c)) : this.deps.store.remove(key); } catch { /* storage full */ }
    const stored = this.#read();
    if (stored && stored.session.session_id === this.session!.session_id) {
      const wall = this.deps.wall().getTime();
      stored.lastSeen = wall; stored.tabs = { ...stored.tabs, [this.#tab]: wall };
      this.#write(stored);
    }
  }

  /** The page is being hidden for good, or put into the back-forward cache. */
  pagehide() {
    if (!this.session) return;
    const ended = this.#clock.exit(this.deps.now(), "pagehide");
    if (ended) this.emit("screen_visit", visitData(ended), ended.screen, ended.mode);
    this.deps.store.remove(`research.visit.${this.session.session_id}.${this.#tab}`);
    void this.#outbox?.flush(true);
  }

  /** The page came back from the back-forward cache: the same screen starts a new stay. */
  pageshow() {
    if (!this.session || !this.#screen.screen) return;
    const s = this.#screen;
    this.#screen = { screen: null, mode: null };
    this.screen(s.screen!, s.mode);
  }

  async end(reason: "participant" | "moderator" | "timeout") {
    if (!this.session) return;
    const ended = this.#clock.exit(this.deps.now(), "session_end");
    if (ended) this.emit("screen_visit", visitData(ended), ended.screen, ended.mode);
    this.emit("session_end", { reason, queued_lost: this.#outbox?.dropped ?? 0 });
    const id = this.session.session_id;
    await this.#outbox?.flush();
    if (this.#outbox?.size === 0) this.#outbox.clear();
    this.deps.store.remove(`research.visit.${id}.${this.#tab}`);
    this.#write(null);
    this.deps.tabStore.remove("research.tab.session");
    this.session = null;
    this.#screen = { screen: null, mode: null };
  }
}

const flat = (s: ResearchSession): ResearchEvent["data"] => ({
  study: s.study, cycle: s.cycle, protocol_version: s.protocol_version, participant: s.participant, returning: s.returning,
  moderated: s.moderated, consent_at: s.consent_at, build: s.build, corpus: s.corpus, viewport: s.viewport,
});

export const visitData = (v: ScreenVisit): ResearchEvent["data"] => ({
  elapsed_ms: v.elapsed_ms, visible_ms: v.visible_ms, active_ms: v.active_ms, audio_ms: v.audio_ms, ended: v.ended,
});
