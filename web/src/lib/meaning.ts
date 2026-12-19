// The sentence model in the browser, loaded the first time someone asks a question.
//
// search.json names the model and its revision. The model files are served with the app
// from models/ (npm run models puts them there) and the build bundles the ONNX runtime, so
// the app doesn't depend on other servers while it runs. If anything fails, asking still works by
// names alone, only without ranking by meaning.
import { decodeVectors } from "./ask.ts";
import { dataBase } from "./data.ts";
import type { MeaningReply, MeaningRequest } from "./meaning.worker.ts";
// The CPU build of the ONNX runtime (see vite.config.ts). Importing the files here makes the
// build ship them; otherwise transformers.js would fetch them from a CDN.
import ortWasm from "onnxruntime-web/ort-wasm-simd-threaded.wasm?url";
import ortModule from "onnxruntime-web/ort-wasm-simd-threaded.mjs?url";

export interface SearchIndex {
  model: { repo_id: string; revision: string; dtype: "q8" | "fp32"; max_tokens: number };
  dimension: number;
  passages: Map<string, Int8Array>;
  topics: { ids: string[]; vectors: Int8Array[] };
}

interface RawIndex {
  model: SearchIndex["model"];
  dimension: number;
  passages: { ids: string[]; data: string };
  topics: { ids: string[]; data: string };
}

type Embed = (texts: string[]) => Promise<Float32Array[]>;

let index: Promise<SearchIndex | null> | null = null;
let embedder: Promise<Embed | null> | null = null;

/** The vectors of the archive, or null when the export has none. */
export function loadIndex(base = dataBase()): Promise<SearchIndex | null> {
  index ??= fetch(`${base}/search.json`).then(async (r) => {
    if (!r.ok) return null;
    const raw = (await r.json()) as RawIndex;
    const passages = decodeVectors(raw.passages.data, raw.dimension);
    return { model: raw.model, dimension: raw.dimension,
      passages: new Map(raw.passages.ids.map((id, i) => [id, passages[i]])),
      topics: { ids: raw.topics.ids, vectors: decodeVectors(raw.topics.data, raw.dimension) } };
  }).catch(() => null);
  return index;
}

/** A function that turns texts into normalized vectors, or null when the model can't load. */
export function loadModel(model: SearchIndex["model"]): Promise<Embed | null> {
  embedder ??= inWorker(model).catch((err) => {
    console.warn("The sentence model could not run in a worker, it runs on the page instead.", err);
    return onPage(model);
  });
  return embedder;
}

// Paths from the site root, worked out from the page. A relative path would be resolved against
// the library's own module, and a full URL is not treated as local.
const modelPath = () => new URL("models/", location.href).pathname;
const wasmPaths = () => ({ wasm: new URL(ortWasm, location.href).href, mjs: new URL(ortModule, location.href).href });

/** The model in a worker, so the page keeps moving while it loads and while it answers. */
function inWorker(model: SearchIndex["model"]): Promise<Embed | null> {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL("./meaning.worker.ts", import.meta.url), { type: "module" });
    const waiting = new Map<number, (v: Float32Array[] | null) => void>();
    let next = 0;
    worker.onerror = (e) => reject(e);
    worker.onmessage = (ev: MessageEvent<MeaningReply>) => {
      const m = ev.data;
      if (m.type === "loaded") {
        if (!m.ok) { worker.terminate(); reject(new Error(m.error)); return; }
        resolve((texts) => new Promise((done, fail) => {
          const id = next++;
          waiting.set(id, (v) => (v ? done(v) : fail(new Error("The model gave no vectors."))));
          worker.postMessage({ type: "embed", id, texts } satisfies MeaningRequest);
        }));
      } else { waiting.get(m.id)?.(m.vectors); waiting.delete(m.id); }
    };
    const w = wasmPaths();
    worker.postMessage({ type: "load", repo: model.repo_id, dtype: model.dtype, revision: model.revision, modelPath: modelPath(), wasm: w.wasm, mjs: w.mjs } satisfies MeaningRequest);
  });
}

/** The model on the page itself, where workers are not available. */
async function onPage(model: SearchIndex["model"]): Promise<Embed | null> {
  try {
    const { env, pipeline } = await import("@huggingface/transformers");
    // Only the copy served with the app, never the Hugging Face servers.
    env.allowLocalModels = true;
    env.allowRemoteModels = false;
    env.localModelPath = modelPath();
    if (env.backends.onnx.wasm) env.backends.onnx.wasm.wasmPaths = wasmPaths();
    const extract = await pipeline("feature-extraction", model.repo_id, { dtype: model.dtype, revision: model.revision });
    return async (texts: string[]) => {
      const out = await extract(texts, { pooling: "mean", normalize: true });
      const flat = out.data as Float32Array, dim = out.dims[1];
      return texts.map((_, i) => flat.slice(i * dim, (i + 1) * dim));
    };
  } catch (err) {
    console.warn("The sentence model could not be loaded, questions use names only.", err);
    return null;
  }
}
