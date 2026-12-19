// The feedback reminder: after every few minutes of exploration (feedback.reminder_minutes, 5 by
// default) a small card under the Feedback button invites the participant to say how it is going.
//
// One clock for the whole visit. It starts the first time the map is entered and then counts on
// every screen the visit goes to, so moving between pages neither restarts nor duplicates it. It
// counts only while the page is visible and nothing else is asked of the participant: not while the
// feedback panel is open, not while the card itself is showing, and not on the way in (the start
// page, which has no Feedback button). Opening the panel, sending feedback or opening the
// questionnaire starts the count again from zero, so the next card comes a full interval after the
// participant last took part.
//
// Cost: no polling. One timeout set for exactly the time left, cleared and set again only when the
// counting state changes. What has been counted survives a reload of the tab (sessionStorage).

export interface ReminderStore { get(k: string): string | null; set(k: string, v: string): void }

export interface ReminderDeps {
  now: () => number;
  setTimer: (fn: () => void, ms: number) => unknown;
  clearTimer: (t: unknown) => void;
  store: ReminderStore | null;
  /** Called when a card is due; `minutes` is the exploration time of the visit so far. */
  show: (minutes: number) => void;
}

/** What decides whether time counts. */
export interface ReminderState {
  /** Reminders are on for this deployment. */
  enabled: boolean;
  /** The page is visible. */
  visible: boolean;
  /** The current screen is the map. */
  onMap: boolean;
  /** The current screen has the Feedback button (every screen but the way in). */
  hasButton: boolean;
  /** The feedback panel or the card is open. */
  busy: boolean;
}

const KEY = "spoken-record:feedback-reminder";

export class ReminderClock {
  private started = false;
  /** Counted toward the next card, and in all, in ms. */
  private counted = 0;
  private total = 0;
  private since: number | null = null;
  private timer: unknown = null;
  private state: ReminderState = { enabled: false, visible: true, onMap: false, hasButton: false, busy: false };

  private interval: number;
  private deps: ReminderDeps;

  constructor(interval: number, deps: ReminderDeps) {
    this.interval = interval; this.deps = deps;
    try {
      const saved = JSON.parse(deps.store?.get(KEY) ?? "null");
      if (saved && typeof saved.counted === "number" && typeof saved.total === "number") {
        this.started = !!saved.started; this.counted = Math.max(0, saved.counted); this.total = Math.max(0, saved.total);
      }
    } catch { /* a damaged entry starts the visit afresh */ }
  }

  /** Whether the clock is counting now. */
  get running() { return this.since !== null; }
  /** Time counted toward the next card, in ms (for tests and the eval scripts). */
  get elapsed() { return this.counted + (this.since === null ? 0 : this.deps.now() - this.since); }

  /** The app's state changed: start, stop or keep counting. Cheap when nothing that matters changed. */
  update(next: Partial<ReminderState>) {
    this.state = { ...this.state, ...next };
    const s = this.state;
    if (s.enabled && s.onMap) this.started = true;
    const counting = s.enabled && this.started && s.visible && s.hasButton && !s.busy && this.interval > 0;
    if (counting === this.running) return;
    if (counting) { this.since = this.deps.now(); this.schedule(); }
    else this.pause();
  }

  /** The participant took part (opened the panel, sent feedback, opened the questionnaire). */
  restart() {
    const was = this.running;
    this.pause();
    this.counted = 0;
    this.save();
    if (was) { this.since = this.deps.now(); this.schedule(); }
  }

  stop() { this.pause(); }

  private schedule() {
    this.deps.clearTimer(this.timer);
    this.timer = this.deps.setTimer(() => this.due(), Math.max(0, this.interval - this.counted));
  }

  private pause() {
    this.deps.clearTimer(this.timer); this.timer = null;
    if (this.since !== null) {
      const d = this.deps.now() - this.since;
      this.counted += d; this.total += d; this.since = null;
    }
    this.save();
  }

  private due() {
    this.timer = null;
    if (this.since === null) return;
    const d = this.deps.now() - this.since;
    this.total += d; this.counted = 0; this.since = this.deps.now();
    this.save();
    // The card makes the state busy, which pauses the clock until it is dismissed.
    this.deps.show(Math.max(1, Math.round(this.total / 60000)));
    if (this.since !== null) this.schedule();
  }

  private save() {
    try { this.deps.store?.set(KEY, JSON.stringify({ started: this.started, counted: Math.round(this.counted), total: Math.round(this.total) })); }
    catch { /* storage full or blocked: the count lives in memory only */ }
  }
}
