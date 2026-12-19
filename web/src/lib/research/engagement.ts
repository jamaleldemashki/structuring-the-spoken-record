// Time on a screen, measured four ways, because they answer different questions and none of them
// says the screen was useful:
//
//   elapsed  from entering the screen to leaving it (monotonic clock, not the wall clock)
//   visible  the part of that time in which the page was visible (Page Visibility API)
//   active   the part of the visible time that lies within idle_ms of the last input, or in which
//            audio played; an estimate, see below
//   audio    the part of the stay in which the episode audio played, visible or not
//
// "Active" is an estimate with a known bias in both directions. Reading a passage or studying a
// picture without touching anything for longer than idle_ms is counted as inactive; a window left
// open on screen for up to idle_ms after the last input counts as active. Listening keeps a stay
// active even without input. The idle limit is configurable (config.telemetry.idle_seconds).
//
// The clock is passed in, so the measurement is tested without waiting. State changes only at
// events, so each event first adds the time since the previous one under the old state (advance).

import type { ScreenVisit } from "./schema.ts";

export interface Checkpoint {
  screen: string; mode: string | null; entered_t: number;
  elapsed_ms: number; visible_ms: number; active_ms: number; audio_ms: number;
}

export class ScreenClock {
  #screen: string | null = null;
  #mode: string | null = null;
  #entered = 0;
  #cursor = 0;
  #visible: boolean;
  #audio = false;
  #lastInput = -Infinity;
  #v = 0; #a = 0; #au = 0;

  private idleMs: number;
  constructor(idleMs: number, visible: boolean) { this.idleMs = idleMs; this.#visible = visible; }

  get screen() { return this.#screen; }

  #advance(now: number) {
    const from = this.#cursor, span = Math.max(0, now - from);
    if (span && this.#screen !== null) {
      if (this.#audio) this.#au += span;
      if (this.#visible) {
        this.#v += span;
        // Active while within idleMs of the last input, or throughout while audio plays.
        if (this.#audio) this.#a += span;
        else this.#a += Math.max(0, Math.min(now, this.#lastInput + this.idleMs) - from);
      }
    }
    this.#cursor = Math.max(from, now);
  }

  /** Enters a screen; returns the stay that ended, if there was one. */
  enter(screen: string, mode: string | null, now: number): ScreenVisit | null {
    const ended = this.#screen !== null ? this.exit(now, "navigate") : null;
    this.#screen = screen; this.#mode = mode; this.#entered = now; this.#cursor = now;
    this.#v = this.#a = this.#au = 0;
    // Arriving on a screen is itself an input: the press that led here.
    this.#lastInput = now;
    return ended;
  }

  exit(now: number, ended: ScreenVisit["ended"]): ScreenVisit | null {
    if (this.#screen === null) return null;
    this.#advance(now);
    const visit: ScreenVisit = { screen: this.#screen, mode: this.#mode, entered_t: this.#entered,
      elapsed_ms: Math.round(now - this.#entered), visible_ms: Math.round(this.#v), active_ms: Math.round(this.#a), audio_ms: Math.round(this.#au), ended };
    this.#screen = null;
    return visit;
  }

  input(now: number) { this.#advance(now); this.#lastInput = now; }
  visibility(visible: boolean, now: number) { this.#advance(now); this.#visible = visible; }
  audio(playing: boolean, now: number) { this.#advance(now); this.#audio = playing; }

  /** The stay so far, to be kept in storage: if the page dies, the next start reports it up to here. */
  checkpoint(now: number): Checkpoint | null {
    if (this.#screen === null) return null;
    this.#advance(now);
    return { screen: this.#screen, mode: this.#mode, entered_t: this.#entered, elapsed_ms: Math.round(now - this.#entered),
      visible_ms: Math.round(this.#v), active_ms: Math.round(this.#a), audio_ms: Math.round(this.#au) };
  }
}

/** A stay that was never closed (the page crashed or was killed), as far as its last checkpoint. */
export const recoveredVisit = (c: Checkpoint): ScreenVisit => ({ ...c, ended: "recovered" });
