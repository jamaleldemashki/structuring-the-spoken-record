// Light on the map, drawn on two canvases around the graph without changing it.
//   under: a soft glow behind each topic. In the dark theme every topic glows a little and what is
//          pointed at or selected glows strongly, over a field of faintly twinkling stars; on paper
//          only what is pointed at or selected glows.
//   over:  small lights flowing along the links, a slow pulse around the selected topic, and in the
//          dark a small highlight on each topic, as on a lit sphere.
// The lights are a signal, not decoration: they run in short bursts (BURST_MS) and are otherwise off.
// Entering the map starts one over every named relation, from subject to object; selecting a topic
// starts one over its own visible links only, its outgoing relations and its undirected links (shared
// discussion, episode mentions), which carry the light outward from the selection, since they have
// no direction of their own. A new burst replaces the running one. Zooming, panning and pointing
// never start one. One loop draws everything and runs only while something moves (a burst, the
// pulse, the stars); otherwise the layers are redrawn when cytoscape draws.
// The graph, its layout and its clicks stay with cytoscape. Under reduced motion nothing moves:
// the glow is drawn when the graph is drawn, and a burst shows its lights standing still.
import type cytoscape from "cytoscape";
import { reducedMotion } from "./motion.ts";
import { cssToken, typeStyle } from "./entityStyle.ts";

/** Above this many topics only what is pointed at or selected glows, to keep each frame cheap. */
const GLOW_ALL_LIMIT = 900;
/** Lights per relation, and their speed in screen pixels per second. */
const LIGHTS = 2, SPEED = 55;
/** How long a burst of lights runs, and how long it takes to fade in and out. */
export const BURST_MS = 5000;
const FADE_IN_MS = 350, FADE_OUT_MS = 800;

/** The lights a burst draws: an edge and the end the light leaves from. */
type Lane = { edge: cytoscape.EdgeSingular; from: "source" | "target"; seed: number };

/** The lanes of a burst. `from` null: every named relation, subject to object. A topic: its
 *  outgoing named relations, and its undirected links leaving from it. Dimmed or hidden links and
 *  relations coming in are left out. */
export function burstLanes(cy: cytoscape.Core, from: string | null): Lane[] {
  const lanes: Lane[] = [];
  const visible = (e: cytoscape.EdgeSingular) => !e.hasClass("dim") && e.visible();
  if (from === null) {
    cy.edges(".relation").forEach((edge, i) => { if (visible(edge)) lanes.push({ edge, from: "source", seed: i }); });
    return lanes;
  }
  const node = cy.getElementById(from);
  if (!node.length || !node.isNode()) return lanes;
  node.connectedEdges().forEach((edge, i) => {
    if (!visible(edge) || edge.source().same(edge.target())) return;
    const out = edge.source().id() === from;
    if (edge.hasClass("relation")) { if (out) lanes.push({ edge, from: "source", seed: i }); }
    else lanes.push({ edge, from: out ? "source" : "target", seed: i });
  });
  return lanes;
}

export function startLight(cy: cytoscape.Core, under: HTMLCanvasElement, over: HTMLCanvasElement,
                           selected: () => string | null, paused: () => boolean) {
  const reduce = reducedMotion();
  const a = under.getContext("2d")!, b = over.getContext("2d")!;
  let colours = new Map<string, string>(), sprites = new Map<string, HTMLCanvasElement>();
  let dark = false, glow = 0.3, accent = "#000", raf = 0, W = 0, H = 0, dirty = true;
  const t0 = performance.now();
  // The one burst there can be: whose lanes, how long it has run (only time the map is drawn counts,
  // so a burst started while the layout settles is seen in full), and its lanes, found again when
  // the drawn elements change.
  let burst: { from: string | null; ran: number; lanes: Lane[] | null } | null = null;
  let lastFrame = 0;
  // Faint stars: place in the window, depth (for parallax and size), speed and phase of twinkling.
  const dust = Array.from({ length: 320 }, (_, i) => {
    const r = (k: number) => { const x = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453; return x - Math.floor(x); };
    return { x: r(1), y: r(2), z: 0.2 + r(3) * 0.8, s: 0.5 + r(4) * 2, p: r(5) * 6.28 };
  });

  function theme() {
    dark = getComputedStyle(document.documentElement).colorScheme.includes("dark");
    glow = parseFloat(cssToken("glow")) || 0.3;
    accent = cssToken("accent");
    colours = new Map(); sprites = new Map(); dirty = true;
  }
  function colourOf(type: string) {
    if (!colours.has(type)) {
      const c = cssToken(typeStyle(type).token);
      colours.set(type, c);
      const s = document.createElement("canvas"); s.width = s.height = 96;
      const g = s.getContext("2d")!, grad = g.createRadialGradient(48, 48, 0, 48, 48, 48);
      grad.addColorStop(0, c); grad.addColorStop(0.3, c + "80"); grad.addColorStop(1, c + "00");
      g.fillStyle = grad; g.fillRect(0, 0, 96, 96); sprites.set(type, s);
    }
    return colours.get(type)!;
  }
  function resize() {
    const dpr = Math.min(2, devicePixelRatio || 1);
    W = under.clientWidth; H = under.clientHeight;
    for (const [c, x] of [[under, a], [over, b]] as const) { c.width = W * dpr; c.height = H * dpr; x.setTransform(dpr, 0, 0, dpr, 0, 0); }
    dirty = true;
  }
  const strong = (n: cytoscape.NodeSingular) => n.hasClass("hover") || n.hasClass("pointed") || n.hasClass("focus") || n.id() === selected();
  const onScreen = (p: cytoscape.Position, m: number) => p.x > -m && p.y > -m && p.x < W + m && p.y < H + m;

  function drawGlow(time: number) {
    a.clearRect(0, 0, W, H);
    if (dark) {
      const pan = cy.pan();
      a.fillStyle = "#eaedf8";
      for (const d of dust) {
        const x = ((d.x * W + pan.x * 0.05 * d.z) % W + W) % W, y = ((d.y * H + pan.y * 0.05 * d.z) % H + H) % H;
        a.globalAlpha = (0.12 + 0.24 * Math.sin(time * 0.0012 * d.s + d.p) ** 2) * d.z;
        a.fillRect(x, y, d.z * 1.4, d.z * 1.4);
      }
    }
    const nodes = cy.nodes();
    const all = dark && nodes.length <= GLOW_ALL_LIMIT;
    a.globalCompositeOperation = dark ? "lighter" : "multiply";
    nodes.forEach((n) => {
      if (n.data("episode") || n.hasClass("dim")) return;
      const hot = strong(n);
      if (!hot && !all) return;
      const p = n.renderedPosition(), r = n.renderedWidth() / 2;
      if (!onScreen(p, r * 6)) return;
      colourOf(n.data("type"));
      const size = r * (dark ? (hot ? 7.5 : 5) : 4.5);
      a.globalAlpha = Math.min(1, glow * (hot ? (dark ? 1.25 : 0.9) : 0.45));
      a.drawImage(sprites.get(n.data("type"))!, p.x - size, p.y - size, size * 2, size * 2);
    });
    a.globalCompositeOperation = "source-over";
    a.globalAlpha = 1;
  }

  function drawBurst(time: number) {
    if (!burst) return;
    burst.lanes ??= burstLanes(cy, burst.from);
    const fade = Math.min(1, burst.ran / FADE_IN_MS, (BURST_MS - burst.ran) / FADE_OUT_MS);
    if (fade <= 0) return;
    if (dark) b.globalCompositeOperation = "lighter";
    for (const { edge, from, seed } of burst.lanes) {
      if (edge.removed() || edge.hasClass("dim")) continue;
      const s = from === "source" ? edge.source() : edge.target(), t = from === "source" ? edge.target() : edge.source();
      const p = s.renderedPosition(), q = t.renderedPosition();
      if (!onScreen(p, 40) && !onScreen(q, 40)) continue;
      const len = Math.hypot(q.x - p.x, q.y - p.y);
      if (len < 12) continue;
      const hot = edge.hasClass("hover") || edge.hasClass("near") || edge.selected();
      b.fillStyle = dark ? colourOf(s.data("type")) : accent;
      for (let k = 0; k < LIGHTS; k++) {
        const at = reduce ? (k + 1) / (LIGHTS + 1) : ((time / 1000) * SPEED / len + k / LIGHTS + (seed * 0.618) % 1) % 1;
        b.globalAlpha = fade * (hot ? 1 : 0.6) * Math.sin(at * Math.PI);
        b.beginPath(); b.arc(p.x + (q.x - p.x) * at, p.y + (q.y - p.y) * at, hot ? 2.4 : 1.6, 0, 6.283); b.fill();
      }
    }
    b.globalCompositeOperation = "source-over";
  }

  function drawLights(time: number) {
    b.clearRect(0, 0, W, H);
    drawBurst(time);
    // A small highlight on each plain topic in the dark, so it reads as a lit sphere, not a disc.
    if (dark && cy.nodes().length <= GLOW_ALL_LIMIT) {
      b.fillStyle = "#ffffff";
      cy.nodes().forEach((n) => {
        if (n.data("episode") || n.hasClass("dim") || n.data("ring")) return;
        const r = n.renderedWidth() / 2;
        if (r < 3 || (n.data("image") && r * 2 >= 24)) return;
        const p = n.renderedPosition();
        if (!onScreen(p, 10)) return;
        b.globalAlpha = 0.45;
        b.beginPath(); b.arc(p.x - r * 0.28, p.y - r * 0.28, r * 0.33, 0, 6.283); b.fill();
      });
    }
    const id = selected();
    const n = id ? cy.getElementById(id) : null;
    if (n && n.length && n.isNode()) {
      const p = n.renderedPosition(), r = n.renderedWidth() / 2 + 6 + (reduce ? 0 : Math.sin(time / 380) * 1.6);
      b.globalAlpha = 0.7; b.strokeStyle = accent; b.lineWidth = 1.5;
      b.beginPath(); b.arc(p.x, p.y, r, 0, 6.283); b.stroke();
    }
    b.globalAlpha = 1;
  }

  /** Whether the next frame must come without cytoscape drawing: something on the layers moves. */
  const moving = () => !paused() && !document.hidden &&
    (burst !== null || (!reduce && (dark || selected() !== null)));

  function frame(now: number) {
    raf = 0;
    const step = lastFrame ? Math.min(100, now - lastFrame) : 0;
    lastFrame = now;
    if (paused()) { a.clearRect(0, 0, W, H); b.clearRect(0, 0, W, H); dirty = true; lastFrame = 0; return; }
    if (burst) { burst.ran += step; if (burst.ran >= BURST_MS) burst = null; }
    // On paper the glow follows the graph and is redrawn only when the graph was. In the dark
    // the stars twinkle, so it is drawn every frame.
    if (dirty || (dark && !reduce)) { drawGlow(now - t0); dirty = false; }
    drawLights(now - t0);
    if (moving()) raf = requestAnimationFrame(frame);
    else lastFrame = 0;
  }
  const wake = () => { if (!raf && !document.hidden) raf = requestAnimationFrame(frame); };
  const redraw = () => { dirty = true; wake(); };
  // Elements added or removed: the burst finds its lanes again on its next frame.
  const relane = () => { if (burst) burst.lanes = null; };

  theme(); resize();
  cy.on("render", redraw);
  cy.on("add remove", relane);
  const sized = new ResizeObserver(resize); sized.observe(under);
  const themed = new MutationObserver(theme); themed.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  const scheme = matchMedia("(prefers-color-scheme: dark)"); scheme.addEventListener("change", theme);
  const visible = () => { lastFrame = 0; wake(); };
  document.addEventListener("visibilitychange", visible);
  raf = requestAnimationFrame(frame);
  return {
    /** Starts a burst over every named relation (null) or over one topic's links, replacing any. */
    flash(from: string | null) { burst = { from, ran: 0, lanes: null }; wake(); },
    /** Ends the burst at once. */
    calm() { if (burst) { burst = null; wake(); } },
    /** Something `paused` or `selected` reads has changed: draw again, and run if anything moves. */
    wake: redraw,
    /** Whether a burst is running, and over whose links (for tests and the eval scripts). */
    get burst() { return burst && { from: burst.from, ran: burst.ran }; },
    stop() {
      cancelAnimationFrame(raf); raf = 0; burst = null;
      cy.off("render", redraw); cy.off("add remove", relane); sized.disconnect(); themed.disconnect();
      scheme.removeEventListener("change", theme); document.removeEventListener("visibilitychange", visible);
    },
  };
}

export type MapLight = ReturnType<typeof startLight>;
