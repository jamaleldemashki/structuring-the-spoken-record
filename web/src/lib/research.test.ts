import { test } from "node:test";
import assert from "node:assert/strict";
import { canStartSession, DEFAULT_CONFIG, parseConfig, researchVisible, surveyUrl } from "./research/config.ts";
import { ScreenClock } from "./research/engagement.ts";
import { buildTables, toCsv } from "./research/export.ts";
import { Outbox, memoryStore } from "./research/outbox.ts";
import { EVENT_NAMES, invalidEvent, invalidFeedback, type ResearchEvent } from "./research/schema.ts";
import { screenOf } from "./research/screens.ts";
import { SYNTHETIC_CONFIG, syntheticExport, World } from "./research/synthetic.ts";
import { makeEntry } from "./research/feedback.ts";
// The server's checks, so client and server agree on the contract.
import { validBatch, validEvent, validFeedback } from "../../functions/api/research/[[path]].js";

test("research is off unless a configuration switches it on, and a typo never switches anything on", () => {
  const none = parseConfig(null);
  assert.equal(none.telemetry.enabled, false);
  assert.equal(none.feedback.enabled, false);
  assert.equal(researchVisible(none), false);
  assert.equal(canStartSession(none), false);
  const typo = parseConfig({ telemetry: { enabled: "true", idle_seconds: 1 }, feedback: { enable: true } });
  assert.equal(typo.telemetry.enabled, false, "a string is not a boolean");
  assert.equal(typo.feedback.enabled, false, "an unknown key is ignored");
  assert.equal(typo.telemetry.idle_seconds, 15, "limits are kept");
  assert.equal(DEFAULT_CONFIG.telemetry.enabled, false);
});

test("a session needs the study, the cycle and the participant information", () => {
  const c = parseConfig({ study: "s", cycle: "3", telemetry: { enabled: true } });
  assert.equal(canStartSession(c), false, "no participant information");
  assert.equal(canStartSession(parseConfig({ ...c, consent: { information: "info", statement: "I agree" } })), true);
});

test("the questionnaire link carries ids only where the study allows it", () => {
  const c = parseConfig({ cycle: "3", survey: { url: "https://survey.example/123?p={participant}&s={session}&c={cycle}" } });
  assert.equal(surveyUrl(c, { participant: "P01", session: "abc" }), "https://survey.example/123?p=&s=&c=");
  const linked = parseConfig({ cycle: "3", survey: { url: "https://survey.example/123?p={participant}&c={cycle}", pass_ids: true } });
  assert.equal(surveyUrl(linked, { participant: "P 01" }), "https://survey.example/123?p=P%2001&c=3");
  // The text shown before the link: kept as given, empty or non-text points dropped.
  const told = parseConfig({ survey: { url: "https://survey.example/1", intro: "About it.", points: ["Ten minutes.", "", 7, "Anonymous."] } });
  assert.equal(told.survey.intro, "About it.");
  assert.deepEqual(told.survey.points, ["Ten minutes.", "Anonymous."]);
  assert.deepEqual(parseConfig({ survey: { points: "not a list" } }).survey.points, []);
  assert.equal(parseConfig({ feedback: { privacy: "Kept anonymously." } }).feedback.privacy, "Kept anonymously.");
  assert.equal(parseConfig({ feedback: { privacy: 3 } }).feedback.privacy, "");
  assert.equal(surveyUrl(parseConfig(null), {}), null);
});

test("screen time: visible, active (input or audio) and audio are measured apart", () => {
  const c = new ScreenClock(60000, true);
  c.enter("episodes", null, 0);
  c.audio(true, 0);
  c.audio(false, 120000);         // two minutes of listening without input
  c.visibility(false, 120000);    // then hidden for a minute
  c.visibility(true, 180000);
  const v = c.exit(185000, "navigate")!;
  assert.deepEqual([v.elapsed_ms, v.visible_ms, v.active_ms, v.audio_ms], [185000, 125000, 120000, 120000]);
  // Reading without input: active only within the idle limit of the last input.
  c.enter("map", "whole", 0);
  c.input(10000);
  const r = c.exit(200000, "navigate")!;
  assert.equal(r.active_ms, 70000, "input at 10 s keeps it active until 70 s");
  assert.equal(r.visible_ms, 200000);
});

test("nothing is recorded before the participant starts a session", async () => {
  const w = new World();
  const t = w.tracker();
  t.screen("map", "whole"); t.emit("item_open", { kind: "item" }); t.tick(); t.flush();
  await Promise.resolve();
  assert.equal(w.received.length, 0);
  assert.equal(t.resume(), false);
});

test("screens are named by the app's views and modes, never by corpus terms", () => {
  const base = { view: "explore", mode: "full", path: null, selectionKind: null, threeD: false, lens: "atlas", hasQuery: false };
  assert.deepEqual(screenOf(base), { screen: "map", mode: "whole" });
  assert.deepEqual(screenOf({ ...base, mode: "focused" }), { screen: "map", mode: "exploration" });
  assert.deepEqual(screenOf({ ...base, path: {} }), { screen: "map", mode: "connection" });
  assert.deepEqual(screenOf({ ...base, threeD: true }), { screen: "map", mode: "whole-3d" });
  assert.deepEqual(screenOf({ ...base, view: "discover", lens: "centuries" }), { screen: "discover", mode: "centuries" });
  assert.deepEqual(screenOf({ ...base, view: "timeline" }), { screen: "timeline", mode: null });
});

test("synthetic sessions: repeats count once, durations are exact, interruptions are reported", async () => {
  const { batches, feedback } = await syntheticExport();
  const t = buildTables(batches, feedback);
  assert.ok(t.quality.duplicates > 0, "a batch sent twice arrived twice");
  assert.equal(new Set(t.events.map((e) => e.event_id)).size, t.events.length, "each event once");
  assert.equal(t.sessions.length, 2, "the offline session never arrived");

  const p1 = t.screen_visits.filter((v) => v.participant === "P01");
  const at = (screen: string, mode: string | null) => p1.find((v) => v.screen === screen && v.mode === mode)!;
  assert.deepEqual([at("map", "whole").elapsed_ms, at("map", "whole").active_ms], [50000, 50000]);
  assert.equal(at("map", "exploration").elapsed_ms, 45000);
  const ep = at("episodes", null);
  assert.deepEqual([ep.elapsed_ms, ep.visible_ms, ep.active_ms, ep.audio_ms, ep.ended], [185000, 125000, 120000, 120000, "session_end"]);
  const s1 = t.sessions.find((s) => s.participant === "P01")!;
  assert.equal(s1.end_reason, "moderator");
  assert.equal(s1.sequence_gaps, 0);

  const s2 = t.sessions.find((s) => s.participant === "P02")!;
  assert.equal(s2.ended_at, null, "closed without an end");
  assert.equal(s2.span_is_lower_bound, true);
  assert.equal(s2.resumes, 1);
  const recovered = t.screen_visits.find((v) => v.participant === "P02" && v.ended === "recovered")!;
  assert.equal(recovered.screen, "discover");
  assert.equal(recovered.elapsed_ms, 55000, "up to the last checkpoint");
  assert.equal(t.screen_visits.find((v) => v.participant === "P02" && v.screen === "timeline")!.ended, "pagehide");
  const issues = t.quality.issues.filter((i) => i.session_id === s2.session_id).map((i) => i.issue);
  assert.ok(issues.some((i) => i.startsWith("no session_end")));
  assert.ok(issues.some((i) => i.startsWith("screen stays recovered")));

  const stat = t.screen_stats.find((s) => s.screen === "episodes")!;
  assert.equal(stat.visits, 1);
  assert.equal(stat.audio_total_ms, 120000);
  assert.equal(t.feedback.length, 1);
  assert.equal(t.feedback[0].participant, "P01", "linked through the session, as configured");
});

test("an offline session keeps its events, and a full outbox counts what it had to drop", async () => {
  const store = memoryStore();
  let up = false;
  const box = new Outbox(store, "s-00000001", "tab1", 100, async () => up, () => "batch-0001x");
  const ev = (i: number) => ({ event_id: `e-${String(i).padStart(8, "0")}` }) as ResearchEvent;
  for (let i = 0; i < 130; i++) box.add(ev(i));
  assert.equal(box.size, 100);
  assert.equal(box.dropped, 30);
  await box.flush();
  const again = new Outbox(store, "s-00000001", "tab1", 100, async () => up, () => "batch-0002x");
  assert.equal(again.size, 100, "kept across a reload");
  up = true;
  await again.flush();
  assert.equal(again.size, 0);
  assert.equal(again.dropped, 0);
});

test("the client's records pass the server's checks, and bad ones are refused by both", async () => {
  const { batches, feedback } = await syntheticExport();
  const all = batches.flatMap((b) => b.events);
  assert.ok(all.length > 10);
  for (const e of all) { assert.equal(invalidEvent(e), null); assert.equal(validEvent(e), true, e.name); }
  // Whole batches as the client sends them, which the server first checks as a whole.
  for (const b of batches) assert.equal(validBatch(b), true, b.batch_id);
  assert.equal(validBatch({ ...batches[0], session_id: "with.dot.tab" }), false);
  for (const f of feedback) { assert.equal(invalidFeedback(f), null); assert.equal(validFeedback(f), true); }
  const bad = { ...all[0], name: "pointer_move" } as unknown as ResearchEvent;
  assert.notEqual(invalidEvent(bad), null);
  assert.equal(validEvent(bad), false);
  assert.equal(validEvent({ ...all[0], data: { text: "x".repeat(500) } }), false, "no long text in events");
  const empty = makeEntry({ kinds: [], rating: null, text: "  " }, { session_id: null, study: "s", cycle: "c", screen: "map", mode: null, item: null, build: "b", corpus: "c", at: new Date() });
  assert.equal(invalidFeedback(empty), "empty");
  assert.equal(validFeedback(empty), false);
  // Both sides know the same event names.
  for (const n of EVENT_NAMES) assert.equal(validEvent({ ...all[0], name: n }), true, n);
});

test("CSV cells are quoted, and text a spreadsheet would run as a formula is defused", () => {
  const csv = toCsv([{ a: 'say "hi", then', b: "=SUM(A1)", c: null, d: 3 }]);
  assert.equal(csv, 'a,b,c,d\n"say ""hi"", then",\'=SUM(A1),,3\n');
});

test("the synthetic configuration is a valid study configuration", () => {
  assert.equal(canStartSession(SYNTHETIC_CONFIG), true);
  assert.equal(SYNTHETIC_CONFIG.tasks.length, 1);
});
