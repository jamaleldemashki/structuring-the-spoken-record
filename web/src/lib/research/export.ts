// From what the server stored to tables for analysis (web/scripts/research-export.ts writes them as
// CSV and JSON). Every event counts once (by event_id), and what is missing is reported, not filled
// in: a stay without times has empty cells, never zeros; a session without an end says so; gaps in a
// tab's sequence numbers and events dropped from a full outbox are counted per session.

import type { FeedbackEntry, ResearchEvent } from "./schema.ts";

export interface StoredBatch { batch_id: string; session_id: string; dropped: number; events: ResearchEvent[]; received_at?: string }

export interface Tables {
  events: Record<string, unknown>[];
  sessions: Record<string, unknown>[];
  screen_visits: Record<string, unknown>[];
  screen_stats: Record<string, unknown>[];
  feedback: Record<string, unknown>[];
  quality: { batches: number; events_received: number; duplicates: number; sessions: number; issues: { session_id: string; issue: string; count: number }[] };
}

const median = (xs: number[]) => { if (!xs.length) return null; const s = [...xs].sort((a, b) => a - b), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);

export function buildTables(batches: StoredBatch[], feedback: FeedbackEntry[]): Tables {
  const seen = new Map<string, ResearchEvent>();
  let received = 0;
  const droppedBy = new Map<string, number>();
  for (const b of batches) {
    droppedBy.set(b.session_id, Math.max(droppedBy.get(b.session_id) ?? 0, b.dropped ?? 0));
    for (const e of b.events ?? []) { received++; if (!seen.has(e.event_id)) seen.set(e.event_id, e); }
  }
  const events = [...seen.values()].sort((a, b) => a.session_id.localeCompare(b.session_id) || a.at.localeCompare(b.at) || a.tab_id.localeCompare(b.tab_id) || a.seq - b.seq);
  const bySession = new Map<string, ResearchEvent[]>();
  for (const e of events) bySession.set(e.session_id, [...(bySession.get(e.session_id) ?? []), e]);

  const issues: Tables["quality"]["issues"] = [];
  const sessions: Record<string, unknown>[] = [];
  const participantOf = new Map<string, string | null>();
  for (const [id, evs] of bySession) {
    const start = evs.find((e) => e.name === "session_start");
    const end = evs.find((e) => e.name === "session_end");
    participantOf.set(id, (start?.data.participant as string | null) ?? null);
    if (!start) issues.push({ session_id: id, issue: "no session_start received", count: 1 });
    if (!end) issues.push({ session_id: id, issue: "no session_end (closed or interrupted)", count: 1 });
    // Gaps in each tab's sequence: events that were produced but never arrived.
    const tabs = new Map<string, number[]>();
    for (const e of evs) if (!(e.name === "screen_visit" && e.data.ended === "recovered" && e.seq === 0)) tabs.set(e.tab_id, [...(tabs.get(e.tab_id) ?? []), e.seq]);
    let gaps = 0;
    for (const seqs of tabs.values()) { const s = [...new Set(seqs)].sort((a, b) => a - b); gaps += s.length ? s.at(-1)! - s[0] + 1 - s.length : 0; }
    if (gaps) issues.push({ session_id: id, issue: "events missing (sequence gaps)", count: gaps });
    const dropped = droppedBy.get(id) ?? 0;
    if (dropped) issues.push({ session_id: id, issue: "events dropped from a full outbox", count: dropped });
    const recovered = evs.filter((e) => e.name === "screen_visit" && e.data.ended === "recovered").length;
    if (recovered) issues.push({ session_id: id, issue: "screen stays recovered from a checkpoint (times are lower bounds)", count: recovered });
    const first = Date.parse(evs[0].at), last = Date.parse(evs.at(-1)!.at);
    sessions.push({
      session_id: id, participant: start?.data.participant ?? null, study: start?.data.study ?? null, cycle: start?.data.cycle ?? null,
      protocol_version: start?.data.protocol_version ?? null, returning: start?.data.returning ?? null, moderated: start?.data.moderated ?? null,
      build: start?.data.build ?? null, corpus: start?.data.corpus ?? null, viewport: start?.data.viewport ?? null,
      started_at: start?.at ?? evs[0].at, ended_at: end?.at ?? null, end_reason: end?.data.reason ?? null,
      // From the first to the last event received: the session's length if it ended, a lower bound if not.
      span_ms: last - first, span_is_lower_bound: !end, tabs: tabs.size,
      resumes: evs.filter((e) => e.name === "session_resume").length, events: evs.length, sequence_gaps: gaps, dropped,
    });
  }

  const visits = events.filter((e) => e.name === "screen_visit").map((e) => ({
    session_id: e.session_id, participant: participantOf.get(e.session_id) ?? null, tab_id: e.tab_id, ended_at: e.at,
    screen: e.screen, mode: e.mode, elapsed_ms: num(e.data.elapsed_ms), visible_ms: num(e.data.visible_ms),
    active_ms: num(e.data.active_ms), audio_ms: num(e.data.audio_ms), ended: e.data.ended ?? null,
  }));

  const stats = new Map<string, typeof visits>();
  for (const v of visits) { const k = v.mode ? `${v.screen}/${v.mode}` : String(v.screen); stats.set(k, [...(stats.get(k) ?? []), v]); }
  const screen_stats = [...stats].sort((a, b) => a[0].localeCompare(b[0])).map(([key, vs]) => {
    const col = (k: "elapsed_ms" | "visible_ms" | "active_ms" | "audio_ms") => vs.map((v) => v[k]).filter((x): x is number => x !== null);
    const [el, vi, ac, au] = [col("elapsed_ms"), col("visible_ms"), col("active_ms"), col("audio_ms")];
    return { screen: key, visits: vs.length, sessions: new Set(vs.map((v) => v.session_id)).size, missing_times: vs.length - el.length,
      recovered: vs.filter((v) => v.ended === "recovered").length,
      elapsed_total_ms: sum(el), elapsed_median_ms: median(el), visible_total_ms: sum(vi), visible_median_ms: median(vi),
      active_total_ms: sum(ac), active_median_ms: median(ac), audio_total_ms: sum(au) };
  });

  const fb = new Map<string, FeedbackEntry>();
  for (const f of feedback) if (!fb.has(f.feedback_id)) fb.set(f.feedback_id, f);
  const feedbackRows = [...fb.values()].sort((a, b) => a.at.localeCompare(b.at)).map((f) => ({
    feedback_id: f.feedback_id, session_id: f.session_id, participant: f.session_id ? participantOf.get(f.session_id) ?? null : null,
    study: f.study, cycle: f.cycle, at: f.at, screen: f.screen, mode: f.mode, item: f.item, kinds: f.kinds.join(";"), rating: f.rating, text: f.text, build: f.build, corpus: f.corpus,
  }));

  return {
    events: events.map((e) => ({ ...e, data: JSON.stringify(e.data) })),
    sessions, screen_visits: visits, screen_stats, feedback: feedbackRows,
    quality: { batches: batches.length, events_received: received, duplicates: received - events.length, sessions: sessions.length, issues },
  };
}

/** CSV with every cell quoted where needed. A cell that a spreadsheet would read as a formula gets a
 *  leading apostrophe, as free text from participants is in these files. */
export function toCsv(rows: Record<string, unknown>[]): string {
  if (!rows.length) return "";
  const cols = [...new Set(rows.flatMap((r) => Object.keys(r)))];
  const cell = (v: unknown) => {
    if (v === null || v === undefined) return "";
    let s = typeof v === "object" ? JSON.stringify(v) : String(v);
    if (/^[=+\-@\t\r]/.test(s) && typeof v === "string") s = `'${s}`;
    return /[",\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => cell(r[c])).join(","))].join("\n") + "\n";
}
