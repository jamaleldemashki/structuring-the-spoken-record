import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { execSync } from "node:child_process";

// The build's identity, written into research records (src/lib/research): the commit, with a mark
// when the working tree had changes, and the day of the build.
function buildId(): string {
  try {
    const commit = execSync("git rev-parse --short HEAD", { stdio: ["ignore", "pipe", "ignore"] }).toString().trim();
    const dirty = execSync("git status --porcelain", { stdio: ["ignore", "pipe", "ignore"] }).toString().trim() ? "+changes" : "";
    return `${commit}${dirty}@${new Date().toISOString().slice(0, 10)}`;
  } catch {
    return `unknown@${new Date().toISOString().slice(0, 10)}`;
  }
}

// Relative base so the static build works from any folder on any web server.
export default defineConfig({
  plugins: [svelte()],
  base: "./",
  define: { __BUILD__: JSON.stringify(buildId()) },
  // The sentence model for questions is small enough for the CPU. transformers.js asks for
  // the WebGPU build of the ONNX runtime, whose files are twice as large (28 MB, over the
  // file limit of some static hosts), so the plain CPU build (14 MB) is used instead.
  resolve: { alias: [{ find: /^onnxruntime-web\/webgpu$/, replacement: "onnxruntime-web/wasm" }] },
  build: {
    rollupOptions: { output: { manualChunks: { graph: ["cytoscape"] } } },
    chunkSizeWarningLimit: 600,
  },
  // The graph layout runs in a module worker (src/lib/layout.worker.ts).
  worker: { format: "es" },
});
