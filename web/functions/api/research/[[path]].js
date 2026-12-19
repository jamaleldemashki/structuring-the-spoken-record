// Research data for the hosted app (Cloudflare Pages Function), behind the site password
// (functions/_middleware.js runs first). Off unless the deployment switches it on:
//
//   RESEARCH_ENABLED        "true" to accept data at all (a Pages environment variable)
//   RESEARCH                a KV namespace binding, where the records are kept
//   RESEARCH_EXPORT_TOKEN   a secret of its own for reading the data back (GET export). The site
//                           password is shared with participants, so it must never open the data.
//
// POST /api/research/events    a batch of events: { batch_id, session_id, dropped, events[] }
// POST /api/research/feedback  one feedback entry
// GET  /api/research/export    everything, as JSON, with the header X-Research-Token
//
// Kept: what the app sent, after checks, and the time it arrived. Not kept: the IP address, the
// user agent, or any request header. Each batch and each feedback entry is stored under its own
// id, so a repeat overwrites itself; the export counts every event once (src/lib/research/export.ts).

const SCHEMA_VERSION = 1;
const NAMES = new Set(["session_start", "session_resume", "session_end", "screen_visit", "search", "search_open", "item_open", "relation_open",
  "exploration_grow", "connection_open", "setting_change", "mode_change", "passage_open", "audio", "feedback_sent", "survey_open", "task"]);
const KINDS = new Set(["positive", "discovery", "difficulty", "technical", "suggestion"]);
const ID = /^[\w-]{8,64}$/;
const MAX_BODY = 256 * 1024;

const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });

function safeValue(v) {
  return v === null || typeof v === "boolean" || (typeof v === "number" && Number.isFinite(v)) || (typeof v === "string" && v.length <= 200);
}

export function validEvent(e) {
  if (!e || e.schema_version !== SCHEMA_VERSION || !NAMES.has(e.name)) return false;
  if (!ID.test(e.event_id) || !ID.test(e.session_id) || !/^[\w-]{4,64}$/.test(e.tab_id)) return false;
  if (!Number.isInteger(e.seq) || e.seq < 0 || !Number.isFinite(e.t_ms) || e.t_ms < 0 || Number.isNaN(Date.parse(e.at))) return false;
  if (e.screen !== null && typeof e.screen !== "string") return false;
  const data = e.data ?? {};
  if (typeof data !== "object" || Array.isArray(data) || Object.keys(data).length > 16) return false;
  return Object.values(data).every(safeValue);
}

export function validBatch(b) {
  return !!b && ID.test(b.batch_id ?? "") && ID.test(b.session_id ?? "") && Array.isArray(b.events) && b.events.length <= 500;
}

export function validFeedback(f) {
  if (!f || f.schema_version !== SCHEMA_VERSION || !ID.test(f.feedback_id)) return false;
  if (f.session_id !== null && !ID.test(f.session_id)) return false;
  if (!Array.isArray(f.kinds) || !f.kinds.every((k) => KINDS.has(k))) return false;
  if (f.rating !== null && !(Number.isInteger(f.rating) && f.rating >= 1 && f.rating <= 5)) return false;
  if (typeof f.text !== "string" || f.text.length > 4000 || typeof f.screen !== "string" || f.screen.length > 64) return false;
  return f.kinds.length > 0 || f.text.trim().length > 0 || f.rating !== null;
}

async function readBody(request) {
  const text = await request.text();
  if (text.length > MAX_BODY) return null;
  try { return JSON.parse(text); } catch { return null; }
}

async function same(a, b) {
  const enc = new TextEncoder();
  const [x, y] = await Promise.all([a, b].map((s) => crypto.subtle.digest("SHA-256", enc.encode(s))));
  const [u, v] = [new Uint8Array(x), new Uint8Array(y)];
  let diff = 0;
  for (let i = 0; i < u.length; i++) diff |= u[i] ^ v[i];
  return diff === 0;
}

async function listAll(kv, prefix) {
  const out = [];
  let cursor;
  do {
    const page = await kv.list({ prefix, cursor });
    for (const k of page.keys) { const v = await kv.get(k.name, "json"); if (v) out.push(v); }
    cursor = page.list_complete ? undefined : page.cursor;
  } while (cursor);
  return out;
}

export async function onRequest({ request, env, params }) {
  if (env.RESEARCH_ENABLED !== "true" || !env.RESEARCH) return json({ error: "research data collection is not enabled" }, 503);
  const path = (params.path ?? []).join("/");
  const now = new Date().toISOString();

  if (request.method === "POST" && path === "events") {
    const batch = await readBody(request);
    if (!validBatch(batch)) return json({ error: "bad batch" }, 400);
    const events = batch.events.filter((e) => validEvent(e) && e.session_id === batch.session_id);
    const stored = { batch_id: batch.batch_id, session_id: batch.session_id, dropped: Number.isInteger(batch.dropped) ? batch.dropped : 0,
      events, rejected: batch.events.length - events.length, received_at: now };
    await env.RESEARCH.put(`batch:${batch.session_id}:${batch.batch_id}`, JSON.stringify(stored));
    return json({ ok: true, kept: events.length, rejected: stored.rejected });
  }

  if (request.method === "POST" && path === "feedback") {
    const f = await readBody(request);
    if (!validFeedback(f)) return json({ error: "bad feedback" }, 400);
    await env.RESEARCH.put(`feedback:${f.feedback_id}`, JSON.stringify({ ...f, received_at: now }));
    return json({ ok: true });
  }

  if (request.method === "GET" && path === "export") {
    const token = request.headers.get("X-Research-Token") ?? "";
    if (!env.RESEARCH_EXPORT_TOKEN || !token || !(await same(token, env.RESEARCH_EXPORT_TOKEN))) return json({ error: "not allowed" }, 403);
    const [batches, feedback] = await Promise.all([listAll(env.RESEARCH, "batch:"), listAll(env.RESEARCH, "feedback:")]);
    return json({ exported_at: now, schema_version: SCHEMA_VERSION, batches, feedback });
  }

  return json({ error: "not found" }, 404);
}
