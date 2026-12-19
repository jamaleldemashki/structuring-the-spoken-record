// Map interaction bench (ARCHITECTURE.md, "Interaction"): drives the built app in headless Chrome
// with real input events through the DevTools protocol (wheel notches, trackpad steps, pinch,
// drag, a tap on a hub) on four graphs, and records per gesture the frame times (rAF), long tasks,
// messages to the layout worker and full restyles.
//
//   npm run build && npx vite preview --port 4173 &
//   node scripts/map-bench.mjs out.json [label]
//
// CHROME sets the browser (default: Google Chrome on macOS). Headless Chrome draws the canvas in
// software at device pixel ratio 2 here, so its frame times are higher than on a real screen with a
// GPU; compare runs with each other, not with a display's refresh rate.
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const [out, label = ""] = process.argv.slice(2);
const W = 1440, H = 900;
const chrome = spawn(process.env.CHROME ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", "--remote-debugging-port=9342", "--hide-scrollbars",
  `--window-size=${W},${H}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), "map-bench-"))}`, "--enable-gpu-rasterization", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let targets; for (let i = 0; i < 40; i++) { try { targets = await (await fetch("http://127.0.0.1:9342/json")).json(); break; } catch { await sleep(250); } }
const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0; const wait = new Map(); const logs = [];
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (wait.has(d.id)) { wait.get(d.id)(d); wait.delete(d.id); }
  if (d.method === "Runtime.exceptionThrown") logs.push("EXC " + d.params.exceptionDetails.exception?.description?.slice(0, 300)); };
const send = (method, params = {}) => new Promise((r) => { const i = ++id; wait.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const js = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }); return r.result?.result?.value; };
await send("Runtime.enable"); await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: W, height: H, deviceScaleFactor: 2, mobile: false });
// Instruments the page before its scripts run.
await send("Page.addScriptToEvaluateOnNewDocument", { source: `
  window.__perf = { frames: [], long: [], posts: {}, rec: false };
  const P = Worker.prototype.postMessage;
  Worker.prototype.postMessage = function (m, t) { if (window.__perf.rec && m && m.type) window.__perf.posts[m.type] = (window.__perf.posts[m.type] || 0) + 1; return P.call(this, m, t); };
  let last = 0; const tick = (t) => { if (window.__perf.rec && last) window.__perf.frames.push(t - last); last = t; requestAnimationFrame(tick); }; requestAnimationFrame(tick);
  new PerformanceObserver((l) => { if (window.__perf.rec) for (const e of l.getEntries()) window.__perf.long.push(e.duration); }).observe({ type: "longtask", buffered: false });
` });
const cyOf = `([...document.querySelectorAll('div')].find(d => d._cyreg)?._cyreg.cy)`;
const startRec = () => js(`(() => { const p = window.__perf; p.frames = []; p.long = []; p.posts = {}; p.restyles = 0; p.rec = true;
  const cy = ${cyOf}; if (cy && !cy.__hooked) { cy.__hooked = true; const s = cy.style(); const u = s.update.bind(s); s.update = () => { p.restyles++; return u(); }; } })()`);
const stopRec = () => js(`(() => { const p = window.__perf; p.rec = false; return { frames: p.frames, long: p.long, posts: p.posts, restyles: p.restyles }; })()`);
const mouse = (type, x, y, extra = {}) => send("Input.dispatchMouseEvent", { type, x, y, ...extra });

function stats(r, ms) {
  const f = [...r.frames].sort((a, b) => a - b);
  const q = (p) => +(f[Math.min(f.length - 1, Math.floor(f.length * p))] ?? 0).toFixed(1);
  return { frames: f.length, fps: +(f.length / (ms / 1000)).toFixed(0), p50: q(0.5), p95: q(0.95), p99: q(0.99), max: q(1),
    over17: f.filter((x) => x > 17.5).length, over33: f.filter((x) => x > 34).length,
    longTasks: r.long.length, longestTask: +Math.max(0, ...r.long).toFixed(0), posts: r.posts, restyles: r.restyles };
}

async function gesture(name, run) {
  await sleep(300);
  await startRec();
  const t0 = Date.now();
  await run();
  await sleep(500); // the glide and the deferred work after the gesture
  const r = await stopRec();
  return { gesture: name, ...stats(r, Date.now() - t0) };
}

const cx = W / 2 + 120, cy0 = H / 2 + 40;
const gestures = [
  ["wheel zoom in (mouse, 12 notches)", async () => { for (let i = 0; i < 12; i++) { await mouse("mouseWheel", cx, cy0, { deltaX: 0, deltaY: -100 }); await sleep(45); } }],
  ["wheel zoom out (mouse, 12 notches)", async () => { for (let i = 0; i < 12; i++) { await mouse("mouseWheel", cx, cy0, { deltaX: 0, deltaY: 100 }); await sleep(45); } }],
  ["trackpad zoom, direction changes (90 events)", async () => { for (let i = 0; i < 90; i++) { await mouse("mouseWheel", cx - 200, cy0, { deltaX: 0, deltaY: (Math.floor(i / 30) % 2 ? 1 : -1) * 6 }); await sleep(8); } }],
  ["pinch zoom (ctrl+wheel, 60 events)", async () => { for (let i = 0; i < 60; i++) { await mouse("mouseWheel", cx, cy0, { deltaX: 0, deltaY: i < 30 ? -4 : 4, modifiers: 2 }); await sleep(8); } }],
  ["drag pan (120 moves)", async () => {
    await mouse("mouseMoved", 300, 820); await mouse("mousePressed", 300, 820, { button: "left", clickCount: 1 });
    for (let i = 1; i <= 120; i++) { await mouse("mouseMoved", 300 + i * 6, 820 - i * 3, { button: "left", buttons: 1 }); await sleep(8); }
    await mouse("mouseReleased", 1020, 460, { button: "left", clickCount: 1 });
  }],
];

const scenarios = [
  ["map, most discussed", "http://localhost:4173/#/map", null],
  ["map, more", "http://localhost:4173/#/map", "More"],
  ["map, all", "http://localhost:4173/#/map", "All"],
  ["exploration, Aquinas", "http://localhost:4173/#/map/ce-f4e998035cb5712614010e1a", null],
];

const results = [];
for (const [name, url, scope] of scenarios) {
  await send("Page.navigate", { url: "about:blank" }); await sleep(200);
  const t0 = Date.now();
  await send("Page.navigate", { url });
  // Ready: the graph has nodes.
  for (let i = 0; i < 200; i++) { if (await js(`(${cyOf})?.nodes().length > 0`)) break; await sleep(50); }
  const ready = Date.now() - t0;
  if (scope) await js(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === ${JSON.stringify(scope)})?.click()`);
  await sleep(scope ? 6000 : 3500);
  const size = await js(`(() => { const cy = ${cyOf}; return { nodes: cy.nodes().length, edges: cy.edges().length }; })()`);
  const row = { scenario: name, ...size, readyMs: ready, gestures: [] };
  for (const [g, run] of gestures) row.gestures.push(await gesture(g, run));
  // Tap the largest node: selection, then wait for what follows it.
  row.gestures.push(await gesture("select a hub (tap)", async () => {
    const p = await js(`(() => { const cy = ${cyOf}; const n = cy.nodes().max((n) => n.degree()).ele; const r = n.renderedPosition(); return [r.x, r.y]; })()`);
    await mouse("mouseMoved", p[0], p[1]); await mouse("mousePressed", p[0], p[1], { button: "left", clickCount: 1 }); await mouse("mouseReleased", p[0], p[1], { button: "left", clickCount: 1 });
    await sleep(1500);
  }));
  results.push(row);
  console.log(name, size, "ready", ready);
  for (const g of row.gestures) console.log("  ", g.gesture.padEnd(46), `fps ${g.fps} p50 ${g.p50} p95 ${g.p95} p99 ${g.p99} max ${g.max} >17 ${g.over17} >33 ${g.over33} long ${g.longTasks}/${g.longestTask}ms restyle ${g.restyles} posts ${JSON.stringify(g.posts)}`);
}
const mem = await js(`performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1e6) : null`);
writeFileSync(out, JSON.stringify({ label, results, heapMB: mem, logs }, null, 1));
if (logs.length) console.log(logs.join("\n"));
chrome.kill(); process.exit(0);
