// Writes an export file of synthetic research sessions (src/lib/research/synthetic.ts), to try the
// export and the analysis without any participant data:
//   node scripts/research-synthetic.ts out/synthetic-export.json
//   node scripts/research-export.ts out/synthetic-export.json out/synthetic-tables
import { writeFileSync } from "node:fs";
import { syntheticExport } from "../src/lib/research/synthetic.ts";

const file = process.argv[2];
if (!file) { console.error("Usage: node scripts/research-synthetic.ts <out.json>"); process.exit(1); }
const data = await syntheticExport();
writeFileSync(file, JSON.stringify({ exported_at: new Date().toISOString(), schema_version: 1, synthetic: true, ...data }, null, 1));
console.log(`${data.batches.length} batches, ${data.feedback.length} feedback entries -> ${file}`);
