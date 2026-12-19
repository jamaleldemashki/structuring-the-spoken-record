// Synthetic research sessions, for developing and checking the instrumentation without any
// participant: the real Tracker runs against a fake clock, fake storage and a fake server. Used by
// the tests (research.test.ts) and by web/scripts/research-synthetic.ts, which writes an export
// file to try the analysis on. Screens and items are made up; nothing comes from a corpus.

import { parseConfig, type ResearchConfig } from "./config.ts";
import type { StoredBatch } from "./export.ts";
import { makeEntry } from "./feedback.ts";
import { memoryStore, type Batch, type Store } from "./outbox.ts";
import type { FeedbackEntry } from "./schema.ts";
import { Tracker } from "./session.ts";

export const SYNTHETIC_CONFIG: ResearchConfig = parseConfig({
  study: "synthetic", cycle: "test", protocol_version: "p0",
  consent: { information: "Synthetic participant information.", statement: "I agree (synthetic)." },
  feedback: { enabled: true }, telemetry: { enabled: true, idle_seconds: 60 }, session: { link_feedback: true },
  tasks: [{ id: "t1", label: "Task one" }],
});

/** A world with one clock: the browser's monotonic time, the wall clock, storage and a server. */
export class World {
  t = 1000;
  wall = Date.parse("2026-12-07T10:00:00Z");
  store: Store = memoryStore();
  received: StoredBatch[] = [];
  /** When false, the server is unreachable and batches stay queued. */
  online = true;
  /** Count of answers lost on the way back: the batch arrived but the client sends it again. */
  loseAnswers = 0;
  #ids = 0;
  id = () => `syn-${(this.#ids++).toString(36).padStart(8, "0")}`;
  advance(ms: number) { this.t += ms; this.wall += ms; }
  send = async (b: Batch) => {
    if (!this.online) return false;
    this.received.push(structuredClone({ ...b, received_at: new Date(this.wall).toISOString() }));
    if (this.loseAnswers > 0) { this.loseAnswers--; return false; }
    return true;
  };
  tracker(config = SYNTHETIC_CONFIG, tabStore: Store = memoryStore(), visible = () => true) {
    return new Tracker(config, { store: this.store, tabStore, now: () => this.t, wall: () => new Date(this.wall), send: this.send, visible,
      build: "synthetic-build", corpus: "synthetic-corpus:3ep:10items", width: () => 1440, id: this.id });
  }
}

/** A few sessions with the situations the export must handle: repeats, an interrupted session that
 *  is resumed, a crash that is never resumed, a hidden tab and audio. */
export async function syntheticExport(): Promise<{ batches: StoredBatch[]; feedback: FeedbackEntry[] }> {
  const w = new World();
  const feedback: FeedbackEntry[] = [];

  // P01: a full moderated session with a task, audio, a hidden tab and a lost answer (a repeat).
  const a = w.tracker();
  a.start({ participant: "P01", returning: true, moderated: true });
  a.screen("map", "whole"); w.advance(20000); a.input(); w.advance(30000);
  a.emit("task", { task: "t1", state: "start" });
  a.screen("map", "exploration"); a.emit("item_open", { kind: "item", id: "x1" }); w.advance(45000);
  a.screen("episodes", null); a.emit("passage_open", { id: "p1" }); a.audio(true); w.advance(120000); a.audio(false);
  a.emit("task", { task: "t1", state: "independent", duration_ms: 165000 });
  a.visibility(false); w.advance(60000); a.visibility(true); w.advance(5000);
  feedback.push(makeEntry({ kinds: ["discovery"], rating: 4, text: "Synthetic: found a link." }, { session_id: a.session!.session_id, study: "synthetic", cycle: "test",
    screen: "episodes", mode: null, item: null, build: "synthetic-build", corpus: "synthetic-corpus:3ep:10items", at: new Date(w.wall) }, w.id));
  w.loseAnswers = 1; a.flush(); await Promise.resolve(); a.flush(); await Promise.resolve();
  await a.end("moderator");

  // P02: reloads in the middle (resumed in the same tab), then closes the page without ending.
  const tab2 = memoryStore();
  const b = w.tracker(SYNTHETIC_CONFIG, tab2);
  b.start({ participant: "P02", returning: false, moderated: false });
  b.screen("discover", "atlas"); w.advance(40000); b.tick(); w.advance(15000); b.tick();
  b.flush(); await Promise.resolve();
  // The page dies without pagehide; 2 minutes later the same tab is opened again.
  w.advance(120000);
  const b2 = w.tracker(SYNTHETIC_CONFIG, tab2);
  b2.resume();
  b2.screen("timeline", null); w.advance(30000);
  b2.pagehide(); await Promise.resolve();

  // P03: offline for its whole session, so everything is still queued at the end (nothing arrives).
  w.online = false;
  const c = w.tracker();
  c.start({ participant: "P03", returning: null, moderated: true });
  c.screen("results", null); w.advance(10000);
  await c.end("participant");
  w.online = true;

  return { batches: w.received, feedback };
}
