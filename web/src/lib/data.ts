import { archivePath } from "./archives.ts";
import { configureTypes } from "./entityStyle.ts";
import { setLargestTopic } from "./forces.ts";
import { passageWeights } from "./strength.ts";
import { SCHEMA_VERSION, type Dataset, type Edge, type Index } from "./types.ts";

const FILES = ["site", "episodes", "passages", "entities", "edges", "related", "summary"] as const;

/**
 * Where the archive's data lives. One build can serve several podcasts side by side:
 * ?archive=<id> reads ./data/<id>/, otherwise ./data/ (archives.ts).
 */
export function dataBase(search = location.search): string {
  const id = archivePath(search);
  return id ? `./data/${id}` : "./data";
}

async function fetchJson(url: string): Promise<unknown> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Could not load ${url.split("/").pop()} (${response.status}). Run "npm run data" with a current export first.`);
  return response.json();
}

/**
 * One export file. A list too large for the host is exported in parts of whole items, and the
 * file itself then names them ({"split_parts": [...]}): they are fetched together and joined in order.
 */
export async function loadFile(base: string, name: string): Promise<unknown> {
  const value = await fetchJson(`${base}/${name}.json`);
  const parts = (value as { split_parts?: unknown } | null)?.split_parts;
  if (!Array.isArray(parts)) return value;
  const lists = await Promise.all(parts.map((part) => fetchJson(`${base}/${part}`)));
  return (lists as unknown[][]).flat();
}

/** Fetch the export files, refusing data written for a different contract version. */
export async function loadDataset(base = dataBase()): Promise<Dataset> {
  const parts = await Promise.all(FILES.map(async (name) => [name, await loadFile(base, name)] as const));
  const ds = Object.fromEntries(parts) as unknown as Dataset;
  // Only exports with the discourse step have claims; the others work as before. A host that answers
  // a missing file with the app's page (the dev server, a host without a 404 page) gives no JSON.
  const claims = await fetch(`${base}/claims.json`).then((r) => (r.ok ? r.json() : undefined)).catch(() => undefined);
  if (Array.isArray(claims)) ds.claims = claims as Dataset["claims"];
  if (ds.site.schema_version !== SCHEMA_VERSION)
    throw new Error(`This data was exported with schema version ${ds.site.schema_version}, but the app reads version ${SCHEMA_VERSION}. Re-run the export-web stage.`);
  configureTypes(ds.site);
  return ds;
}

export function buildIndex(ds: Dataset): Index {
  const entityPassages = new Map<string, Set<string>>();
  const passageEntities = new Map<string, Set<string>>();
  for (const e of ds.entities) {
    const set = new Set(e.occurrences.map((o) => o.passage_id));
    entityPassages.set(e.id, set);
    for (const p of set) {
      if (!passageEntities.has(p)) passageEntities.set(p, new Set());
      passageEntities.get(p)!.add(e.id);
    }
  }
  const edgesOf = new Map<string, Edge[]>();
  for (const ed of ds.edges) {
    for (const id of [ed.source, ed.target]) {
      if (!edgesOf.has(id)) edgesOf.set(id, []);
      edgesOf.get(id)!.push(ed);
    }
  }
  const index = {
    site: ds.site,
    episode: new Map(ds.episodes.map((e) => [e.id, e])),
    passage: new Map(ds.passages.map((p) => [p.id, p])),
    entity: new Map(ds.entities.map((e) => [e.id, e])),
    entityPassages,
    passageEntities,
    edgesOf,
    passageWeight: new Map<string, number>(),
  };
  index.passageWeight = passageWeights(index, ds.edges);
  setLargestTopic(Math.max(0, ...[...entityPassages.values()].map((s) => s.size)));
  return index;
}
