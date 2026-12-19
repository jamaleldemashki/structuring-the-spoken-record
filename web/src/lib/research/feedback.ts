// Contextual feedback: written by the participant when they choose to, tied to the screen it was
// written on. Sent at once; if that fails it waits in local storage and is sent with the next
// entry or the next start, so nothing written is lost to a bad connection. Entries are idempotent
// by feedback_id on the server.

import type { Store } from "./outbox.ts";
import { invalidFeedback, newId, SCHEMA_VERSION, type FeedbackEntry, type FeedbackKind } from "./schema.ts";

const PENDING = "research.feedback.pending";

export interface Draft { kinds: FeedbackKind[]; rating: number | null; text: string }

export function makeEntry(d: Draft, ctx: { session_id: string | null; study: string; cycle: string; screen: string; mode: string | null; item: string | null; build: string; corpus: string; at: Date }, id = newId): FeedbackEntry {
  return { schema_version: SCHEMA_VERSION, feedback_id: id(), session_id: ctx.session_id, study: ctx.study, cycle: ctx.cycle, at: ctx.at.toISOString(),
    screen: ctx.screen, mode: ctx.mode, item: ctx.item, kinds: [...new Set(d.kinds)], rating: d.rating, text: d.text.trim(), build: ctx.build, corpus: ctx.corpus };
}

export type Post = (entry: FeedbackEntry) => Promise<boolean>;

export const httpPost = (endpoint: string): Post => async (entry) => {
  const res = await fetch(endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(entry), keepalive: true });
  return res.ok;
};

function pending(store: Store | null): FeedbackEntry[] {
  try { return JSON.parse(store?.get(PENDING) ?? "[]"); } catch { return []; }
}

/** Sends an entry and anything still pending. Resolves to "sent", or "kept" when it waits for the next try. */
export async function sendFeedback(entry: FeedbackEntry | null, post: Post, store: Store | null): Promise<"sent" | "kept" | "invalid"> {
  if (entry && invalidFeedback(entry)) return "invalid";
  const queue = [...pending(store), ...(entry ? [entry] : [])];
  const left: FeedbackEntry[] = [];
  for (const f of queue) {
    try { if (!(await post(f))) left.push(f); } catch { left.push(f); }
  }
  try { left.length ? store?.set(PENDING, JSON.stringify(left)) : store?.remove(PENDING); } catch { /* storage full */ }
  return entry && left.some((f) => f.feedback_id === entry.feedback_id) ? "kept" : "sent";
}
