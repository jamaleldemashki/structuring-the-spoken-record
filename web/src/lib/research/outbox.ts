// Events wait in an outbox in local storage until the server has them, so a failed request, a
// reload or a closed tab loses nothing that was queued. Sending is batched and never in the way of
// the app: it runs on a timer and when the page is hidden, never while the user acts.
//
// Delivery is at least once: a batch whose answer was lost is sent again. The server stores each
// batch under its own id and the export counts every event_id once (export.ts), so repeats do no
// harm. If the outbox is full (the server unreachable for a long time), the oldest events go and
// the loss is counted, so the export can report it instead of hiding it.

import type { ResearchEvent } from "./schema.ts";

export interface Store { get(key: string): string | null; set(key: string, value: string): void; remove(key: string): void }

export const browserStore = (): Store | null => {
  try {
    const s = globalThis.localStorage;
    s.setItem("__research_probe", "1"); s.removeItem("__research_probe");
    return { get: (k) => s.getItem(k), set: (k, v) => s.setItem(k, v), remove: (k) => s.removeItem(k) };
  } catch { return null; }
};

export const memoryStore = (): Store => {
  const m = new Map<string, string>();
  return { get: (k) => m.get(k) ?? null, set: (k, v) => void m.set(k, v), remove: (k) => void m.delete(k) };
};

export interface Batch { batch_id: string; session_id: string; dropped: number; events: ResearchEvent[] }
export type Send = (batch: Batch, final: boolean) => Promise<boolean>;

export class Outbox {
  #key: string;
  #events: ResearchEvent[];
  #dropped: number;
  #sending = false;

  private store: Store; private sessionId: string; private max: number; private send: Send; private newId: () => string;

  /** One outbox per session and tab; batches carry the session id alone. */
  constructor(store: Store, sessionId: string, tab: string, max: number, send: Send, newId: () => string) {
    this.store = store; this.sessionId = sessionId; this.max = max; this.send = send; this.newId = newId;
    this.#key = `research.outbox.${sessionId}.${tab}`;
    const saved = safeParse(store.get(this.#key));
    this.#events = Array.isArray(saved?.events) ? saved.events : [];
    this.#dropped = typeof saved?.dropped === "number" ? saved.dropped : 0;
  }

  get size() { return this.#events.length; }
  get dropped() { return this.#dropped; }

  add(e: ResearchEvent) {
    this.#events.push(e);
    if (this.#events.length > this.max) { this.#dropped += this.#events.length - this.max; this.#events = this.#events.slice(-this.max); }
    this.#save();
  }

  #save() {
    try { this.store.set(this.#key, JSON.stringify({ events: this.#events, dropped: this.#dropped })); } catch { /* storage full: the events stay in memory */ }
  }

  /** Sends what is queued. final: the page is going away (sendBeacon, no answer awaited). */
  async flush(final = false): Promise<void> {
    if (this.#sending && !final) return;
    if (!this.#events.length && !this.#dropped) return;
    const taken = this.#events.slice(0, 200);
    const batch: Batch = { batch_id: this.newId(), session_id: this.sessionId, dropped: this.#dropped, events: taken };
    this.#sending = true;
    try {
      const ok = await this.send(batch, final);
      if (ok) {
        const sent = new Set(taken.map((e) => e.event_id));
        this.#events = this.#events.filter((e) => !sent.has(e.event_id));
        this.#dropped = 0;
        this.#save();
      }
    } catch { /* kept for the next try */ } finally { this.#sending = false; }
  }

  /** After the session has ended and everything is sent. */
  clear() { this.#events = []; this.store.remove(this.#key); }
}

function safeParse(s: string | null): { events?: ResearchEvent[]; dropped?: number } | null {
  if (!s) return null;
  try { return JSON.parse(s); } catch { return null; }
}

/** The browser's way of sending: fetch while the page lives, sendBeacon when it goes. */
export const httpSend = (endpoint: string): Send => async (batch, final) => {
  const body = JSON.stringify(batch);
  if (final && typeof navigator !== "undefined" && navigator.sendBeacon) return navigator.sendBeacon(endpoint, new Blob([body], { type: "application/json" }));
  const res = await fetch(endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: body.length < 60000 });
  return res.ok;
};
