// Research data to analysis tables (src/lib/research/export.ts), as CSV and JSON.
//
//   node scripts/research-export.ts <export.json> <out-dir>
//   node scripts/research-export.ts --url https://<site>/api/research/export <out-dir>
//
// With --url, the export is fetched with the researcher's token (RESEARCH_EXPORT_TOKEN) and the
// site password (SITE_PASSWORD) from the environment, and the raw answer is kept next to the tables
// (raw.json), so every table can be traced back to what the server returned.
// Writes sessions.csv, screen_visits.csv, screen_stats.csv, events.csv, feedback.csv, tables.json
// and quality.json (duplicates, sessions without an end, sequence gaps, dropped and recovered data).

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { buildTables, toCsv } from "../src/lib/research/export.ts";

const args = process.argv.slice(2);
let raw: { batches: never[]; feedback: never[] };
let out: string;
if (args[0] === "--url") {
  const [, url, dir] = args;
  out = dir;
  const token = process.env.RESEARCH_EXPORT_TOKEN, password = process.env.SITE_PASSWORD;
  if (!url || !dir || !token || !password) { console.error("Set RESEARCH_EXPORT_TOKEN and SITE_PASSWORD, and give the URL and an output folder."); process.exit(1); }
  const res = await fetch(url, { headers: { "X-Research-Token": token, Authorization: `Basic ${Buffer.from(`researcher:${password}`).toString("base64")}` } });
  if (!res.ok) { console.error(`Export failed: ${res.status} ${await res.text()}`); process.exit(1); }
  raw = await res.json();
  mkdirSync(out, { recursive: true });
  writeFileSync(join(out, "raw.json"), JSON.stringify(raw, null, 1));
} else {
  const [file, dir] = args;
  if (!file || !dir) { console.error("Usage: node scripts/research-export.ts <export.json> <out-dir>"); process.exit(1); }
  raw = JSON.parse(readFileSync(file, "utf8"));
  out = dir;
  mkdirSync(out, { recursive: true });
}

const t = buildTables(raw.batches ?? [], raw.feedback ?? []);
for (const name of ["sessions", "screen_visits", "screen_stats", "events", "feedback"] as const) writeFileSync(join(out, `${name}.csv`), toCsv(t[name]));
writeFileSync(join(out, "tables.json"), JSON.stringify(t, null, 1));
writeFileSync(join(out, "quality.json"), JSON.stringify(t.quality, null, 1));
console.log(`${t.quality.sessions} sessions, ${t.events.length} events (${t.quality.duplicates} repeats removed), ${t.feedback.length} feedback entries, ${t.quality.issues.length} data quality notes -> ${out}`);
