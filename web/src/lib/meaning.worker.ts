// The sentence model, run off the main thread. Loading it and turning a question into a vector take
// a few hundred milliseconds of work, which on the main thread would stop the page from moving while
// the results come in. The page sends texts and gets their vectors back.
//
//   load   the model to use and where its files are (paths worked out by the page)
//   embed  texts to turn into normalized vectors; the answer carries the same id

export type MeaningRequest =
  | { type: "load"; repo: string; dtype: "q8" | "fp32"; revision: string; modelPath: string; wasm: string; mjs: string }
  | { type: "embed"; id: number; texts: string[] };
export type MeaningReply =
  | { type: "loaded"; ok: boolean; error?: string }
  | { type: "vectors"; id: number; vectors: Float32Array[] | null; error?: string };

type Extract = (texts: string[], options: { pooling: "mean"; normalize: boolean }) => Promise<{ data: Float32Array; dims: number[] }>;
let extract: Promise<Extract | null> | null = null;
const reply = (m: MeaningReply, transfer: Transferable[] = []) => (self as unknown as Worker).postMessage(m, transfer);

self.onmessage = async (ev: MessageEvent<MeaningRequest>) => {
  const m = ev.data;
  if (m.type === "load") {
    extract ??= (async () => {
      try {
        const { env, pipeline } = await import("@huggingface/transformers");
        env.allowLocalModels = true;
        env.allowRemoteModels = false;
        env.localModelPath = m.modelPath;
        if (env.backends.onnx.wasm) env.backends.onnx.wasm.wasmPaths = { wasm: m.wasm, mjs: m.mjs };
        return (await pipeline("feature-extraction", m.repo, { dtype: m.dtype, revision: m.revision })) as unknown as Extract;
      } catch (err) {
        reply({ type: "loaded", ok: false, error: String(err) });
        return null;
      }
    })();
    if (await extract) reply({ type: "loaded", ok: true });
    return;
  }
  const run = extract && (await extract);
  if (!run) return reply({ type: "vectors", id: m.id, vectors: null, error: "no model" });
  try {
    const out = await run(m.texts, { pooling: "mean", normalize: true });
    const dim = out.dims[1];
    const vectors = m.texts.map((_, i) => out.data.slice(i * dim, (i + 1) * dim));
    reply({ type: "vectors", id: m.id, vectors }, vectors.map((v) => v.buffer));
  } catch (err) {
    reply({ type: "vectors", id: m.id, vectors: null, error: String(err) });
  }
};
