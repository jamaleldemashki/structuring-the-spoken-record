// Browser performance baseline of the exploration app, measured in headless Chrome over the DevTools
// protocol. Read-only: it only loads pages. Prints one JSON line per measurement.
//
//   cd web && npm run build && npx vite preview --host 127.0.0.1 --port 4179 --strictPort
//   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new \
//       --remote-debugging-port=9333 --user-data-dir=/tmp/chrome-baseline about:blank
//   node scripts/browser_baseline.mjs http://127.0.0.1:4179/ 9333
//
// Measures: time until the start screen shows the archive (no throttling, 50 and 10 Mbit/s), JS heap,
// script time, requests; then search-box latency for a few queries and long tasks when the map opens.

const [url = "http://127.0.0.1:4179/", port = "9333"] = process.argv.slice(2);
const READY = `!document.querySelector(".state") && document.body.innerText.includes("passages")`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function tab() {
  const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r));
  let id = 0;
  const pending = new Map();
  const events = [];
  ws.addEventListener("message", (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { pending.get(d.id)(d.result ?? d.error); pending.delete(d.id); } else events.push(d);
  });
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const evaluate = async (expression) => (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result?.value;
  return { ws, send, evaluate, events };
}

async function startup(mbps) {
  const { ws, send, evaluate, events } = await tab();
  for (const m of ["Network.enable", "Performance.enable", "Page.enable", "Runtime.enable"]) await send(m);
  await send("Network.setCacheDisabled", { cacheDisabled: true });
  if (mbps) await send("Network.emulateNetworkConditions", { offline: false, latency: 40, downloadThroughput: (mbps * 1e6) / 8, uploadThroughput: 1e6 });
  const t0 = Date.now();
  await send("Page.navigate", { url });
  let ready = null;
  while (Date.now() - t0 < 180000) {
    if (await evaluate(READY)) { ready = Date.now() - t0; break; }
    await sleep(50);
  }
  await sleep(3000);
  const m = Object.fromEntries((await send("Performance.getMetrics")).metrics.map((x) => [x.name, x.value]));
  const bytes = events.filter((e) => e.method === "Network.loadingFinished").reduce((s, e) => s + e.params.encodedDataLength, 0);
  const urls = events.filter((e) => e.method === "Network.requestWillBeSent").map((e) => e.params.request.url);
  ws.close();
  return { measure: "startup", throttle_mbps: mbps ?? null, ready_ms: ready, js_heap_used_mb: +(m.JSHeapUsedSize / 1e6).toFixed(1),
    script_s: +m.ScriptDuration.toFixed(2), layout_s: +m.LayoutDuration.toFixed(2), dom_nodes: m.Nodes,
    transferred_mb: +(bytes / 1e6).toFixed(1), requests: urls.length,
    data_files: urls.filter((u) => new URL(u).pathname.includes("/data/")).length,
    third_party: urls.filter((u) => new URL(u).origin !== new URL(url).origin).length };
}

async function interaction() {
  const { ws, send, evaluate } = await tab();
  await send("Page.navigate", { url });
  while (!(await evaluate(READY))) await sleep(100);
  await sleep(4000);
  const search = {};
  for (const q of ["a", "ari", "aristotle", "free will", "averroes on the intellect", "zzzzqx"]) {
    search[q] = await evaluate(`new Promise((resolve) => {
      const input = document.querySelector('input[type=search]'); input.focus();
      const t0 = performance.now(); input.value = ${JSON.stringify(q)}; input.dispatchEvent(new Event('input', { bubbles: true }));
      requestAnimationFrame(() => requestAnimationFrame(() => resolve({ ms: +(performance.now() - t0).toFixed(1), options: document.querySelectorAll('[role=option]').length })));
    })`);
  }
  await evaluate(`window.__lt = []; new PerformanceObserver((l) => l.getEntries().forEach((e) => window.__lt.push(e.duration))).observe({ type: "longtask" }); true`);
  await evaluate(`(() => { const b = [...document.querySelectorAll("a,button")].find((x) => /Explore the whole map/i.test(x.innerText)); b && b.click(); return !!b })()`);
  await sleep(8000);
  const map = await evaluate(`({ long_tasks: window.__lt.length, longest_ms: Math.round(Math.max(0, ...window.__lt)), heap_mb: Math.round(performance.memory.usedJSHeapSize / 1e6) })`);
  ws.close();
  return { measure: "interaction", search_ms: search, map };
}

for (const mbps of [undefined, undefined, undefined, 50, 10]) console.log(JSON.stringify(await startup(mbps)));
console.log(JSON.stringify(await interaction()));
