<script lang="ts">
  // The archive as a sky behind the home page. It turns slowly, and what is typed in the search
  // field or pointed at below lights up with its neighbours, so the page shows what the map
  // holds before anyone opens it. Decoration only: everything here can also be reached by search.
  // At rest it stays quiet and a veil keeps the middle clear for the text; what lights up comes
  // forward through the veil. The larger people show their portrait, as on the map.
  // It lies under every page (App.svelte). On the way to the map its topics glide to the places
  // they have on the map, and the map comes in over them; on the way back they glide home from
  // there (lib/sky.svelte.ts).
  import { onMount, untrack } from "svelte";
  import { ease, reducedMotion } from "../lib/motion.ts";
  import { mapPlaces, PASSAGE, sky, type Place } from "../lib/sky.svelte.ts";
  import { app } from "../lib/state.svelte.ts";
  import { allTypes, cssToken, typeStyle } from "../lib/entityStyle.ts";
  import { constellation, spread } from "../lib/constellation.ts";

  /** toMap: the topics glide to their places on the map. fromMap: they start there and glide home. */
  // away: the sky gives way as a whole (the words of the longer passage take its place).
  let { passage = null, away = false }: { passage?: "toMap" | "fromMap" | null; away?: boolean } = $props();
  const lit = $derived(sky.lit), pointed = $derived(sky.pointed);

  let canvas: HTMLCanvasElement;
  const { stars, threads } = constellation(app.ds!, new Set(allTypes().filter((t) => t.visibleByDefault).map((t) => t.type)));
  const near = stars.map(() => new Set<number>());
  for (const t of threads) { near[t.a].add(t.b); near[t.b].add(t.a); }
  const at = new Map(stars.map((s, i) => [s.id, i]));
  const box = spread(stars);
  // Per star: how present it is (w), how much it glows (g), how visible its name is (la), and targets.
  const look = stars.map((_, i) => ({ w: 0, wt: 1, g: 0, gt: 0, la: 0, born: i * 7, sx: 0, sy: 0, sr: 0 }));
  const offsets = threads.map((_, i) => ((i * 0.618) % 1));
  /** A person with a portrait shows it from this radius on the screen, drawn at least PORTRAIT_SIZE
   *  across so the face can be made out; smaller ones stay points. */
  const PORTRAIT_FROM = 4, PORTRAIT_SIZE = 9;
  const portraits = new Map<number, HTMLImageElement>();
  stars.forEach((s, i) => {
    if (!s.image || !app.graph.portraits) return;
    const img = new Image(); img.decoding = "async"; img.onload = () => portraits.set(i, img); img.src = s.image;
  });
  const anyLit = $derived(lit.length > 0 || !!pointed);

  // What lights up: the typed matches first, else what is pointed at.
  $effect(() => {
    const matches = lit.map((id) => at.get(id)).filter((i): i is number => i !== undefined);
    const point = pointed ? at.get(pointed) : undefined;
    const centre = new Set(matches.length ? matches : point !== undefined ? [point] : []);
    const halo = new Set<number>();
    for (const i of [...centre].slice(0, 8)) for (const j of near[i]) halo.add(j);
    look.forEach((l, i) => {
      if (!centre.size) { l.wt = 1; l.gt = 0; }
      else if (centre.has(i)) { l.wt = 1; l.gt = 1; }
      else if (halo.has(i)) { l.wt = 0.85; l.gt = 0.3; }
      else { l.wt = 0.35; l.gt = 0; }
    });
    lean = matches.slice(0, 6);
  });
  let lean: number[] = [];

  // The passage under way: which way, since when, and where the topics stand on the map. Without
  // those places (the map is not made yet, or shows 3D) the sky comes forward as a whole instead.
  let glide: { dir: 1 | -1; t0: number; places: Map<string, Place> | null; done: boolean } | null = null;
  // Only how the sky was opened matters here: from the map, it starts at the map's places.
  const fromMap = untrack(() => passage === "fromMap");
  $effect(() => {
    if (!passage || reducedMotion()) { glide = null; return; }
    const now = performance.now();
    glide = { dir: passage === "toMap" ? 1 : -1, t0: now, places: mapPlaces.get?.() ?? null, done: false };
  });
  const gone = stars.map(() => 0);
  let bk = 0;
  const clamp = (v: number) => Math.min(1, Math.max(0, v));

  onMount(() => {
    const ctx = canvas.getContext("2d")!;
    const reduce = reducedMotion();
    let W = 0, H = 0, raf = 0, last = performance.now();
    const t0 = last;
    const cam = { x: 0, y: 0, k: 0.1 };
    let rot = 0, colours: Record<string, string> = {}, sprites: Record<string, HTMLCanvasElement> = {}, dark = false, glow = 0.3;

    function theme() {
      dark = getComputedStyle(document.documentElement).colorScheme.includes("dark");
      glow = parseFloat(cssToken("glow")) || 0.3;
      colours = { bg: cssToken("bg"), ink: cssToken("ink"), co: cssToken("edge-co"), rel: cssToken("edge-relation"), accent: cssToken("accent") };
      for (const s of stars) {
        const token = typeStyle(s.type).token;
        if (!colours[s.type]) { colours[s.type] = cssToken(token); sprites[s.type] = sprite(colours[s.type]); }
      }
    }
    function sprite(colour: string) {
      const c = document.createElement("canvas"); c.width = c.height = 96;
      const g = c.getContext("2d")!, grad = g.createRadialGradient(48, 48, 0, 48, 48, 48);
      grad.addColorStop(0, colour); grad.addColorStop(0.3, colour + "80"); grad.addColorStop(1, colour + "00");
      g.fillStyle = grad; g.fillRect(0, 0, 96, 96); return c;
    }
    function resize() {
      const dpr = Math.min(2, devicePixelRatio || 1);
      W = canvas.clientWidth; H = canvas.clientHeight;
      canvas.width = W * dpr; canvas.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    const fit = () => Math.min(W / (box.x1 - box.x0), H / (box.y1 - box.y0)) * 1.15;

    function frame(now: number) {
      const dt = Math.min(0.05, (now - last) / 1000); last = now;
      const time = now - t0, e = reduce ? 1 : 1 - Math.exp(-dt * 3.5), ef = reduce ? 1 : 1 - Math.exp(-dt * 8);
      if (!reduce && glide?.dir !== 1) rot += dt * 0.016;
      const cos = Math.cos(rot), sin = Math.sin(rot);
      // Lean towards what is typed, so the lit stars come to the middle.
      let tx = 0, ty = 0;
      if (lean.length) {
        for (const i of lean) { tx += stars[i].x * cos - stars[i].y * sin; ty += stars[i].x * sin + stars[i].y * cos; }
        tx = (tx / lean.length) * 0.45; ty = (ty / lean.length) * 0.45;
      }
      // Pointing at the way into the map, the sky leans a little closer; once on the way, the camera
      // moves in while the topics glide out to their places, so the eye travels into the sky.
      bk += ((sky.beckon && !glide ? 1 : 0) - bk) * e;
      const going = glide?.dir === 1 && !reduce;
      cam.x += (tx - cam.x) * e; cam.y += (ty - cam.y) * e;
      cam.k += (fit() * (1 + 0.04 * bk + (going ? 0.16 : 0)) - cam.k) * (going ? ef : e);
      // At rest the sky stays in the background; what lights up comes forward.
      const rest = (dark ? 0.4 : 0.22) + 0.14 * bk;
      ctx.clearRect(0, 0, W, H);
      stars.forEach((s, i) => {
        const l = look[i], appear = reduce || fromMap ? 1 : Math.min(1, Math.max(0, (time - 200 - l.born) / 700));
        l.w += (l.wt * appear - l.w) * ef; l.g += (l.gt - l.g) * ef;
        const x = s.x * cos - s.y * sin, y = s.x * sin + s.y * cos;
        l.sx = (x - cam.x) * cam.k + W / 2; l.sy = (y - cam.y) * cam.k + H * 0.45;
        l.sr = s.r * Math.pow(cam.k, 0.6) * (1 + l.g * 0.25);
      });
      // The passage: how far the sky as a whole is towards the map (0 home, 1 map), and each topic's
      // own way to its place, the most discussed first.
      let pass = 0;
      if (glide && !glide.done) {
        const g = glide;
        // A map made only now has its places a moment later.
        if (!g.places && g.dir === 1 && now - g.t0 < PASSAGE.lead + 150) g.places = mapPlaces.get?.() ?? null;
        const lead = g.dir === 1 ? PASSAGE.lead : 0;
        const raw = clamp((now - g.t0) / (lead + PASSAGE.glide + PASSAGE.spread));
        pass = g.dir === 1 ? ease(raw) : 1 - ease(raw);
        stars.forEach((s, i) => {
          const l = look[i], own = ease(clamp((now - g.t0 - lead - (i / stars.length) * PASSAGE.spread) / PASSAGE.glide));
          const q = g.dir === 1 ? own : 1 - own, to = g.places?.get(s.id);
          // The size settles early, so on the way the topics already read as the map's dots.
          if (to) { l.sx += (to.x - l.sx) * q; l.sy += (to.y - l.sy) * q; l.sr += (to.r - l.sr) * Math.sqrt(q); gone[i] = 0; }
          else if (g.places) gone[i] = q;
          else { const k = 1 + 0.5 * q; l.sx = W / 2 + (l.sx - W / 2) * k; l.sy = H * 0.45 + (l.sy - H * 0.45) * k; gone[i] = 0; }
        });
        if (raw >= 1 && g.dir === -1) { g.done = true; gone.fill(0); }
      }
      const dim = rest + (1 - rest) * pass;
      ctx.lineCap = "round";
      threads.forEach((t, i) => {
        const a = look[t.a], b = look[t.b], alpha = Math.min(a.w * (1 - gone[t.a]), b.w * (1 - gone[t.b])) * dim * (t.relation ? 0.8 : 0.7) * (1 + Math.min(a.g, b.g) * 2);
        if (alpha < 0.02) return;
        ctx.globalAlpha = Math.min(1, alpha); ctx.strokeStyle = t.relation ? colours.rel : colours.co; ctx.lineWidth = t.relation ? 0.9 : 0.7;
        ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.stroke();
        if (t.relation && !reduce && alpha > 0.05) {
          const len = Math.hypot(b.sx - a.sx, b.sy - a.sy) || 1, p = (time * 0.05 / len + offsets[i]) % 1;
          ctx.globalAlpha = Math.min(1, alpha * 1.6) * Math.sin(p * Math.PI); ctx.fillStyle = dark ? colours[stars[t.a].type] : colours.accent;
          ctx.beginPath(); ctx.arc(a.sx + (b.sx - a.sx) * p, a.sy + (b.sy - a.sy) * p, 1.4, 0, 6.283); ctx.fill();
        }
      });
      ctx.globalCompositeOperation = dark ? "lighter" : "multiply";
      stars.forEach((s, i) => {
        const l = look[i], alpha = l.w * (1 - gone[i]) * (dark ? 0.3 + l.g : l.g * 0.7) * glow * (1 - pass);
        if (alpha < 0.01) return;
        const r = l.sr * (dark ? 5 : 3.5); ctx.globalAlpha = Math.min(1, alpha); ctx.drawImage(sprites[s.type], l.sx - r, l.sy - r, r * 2, r * 2);
      });
      ctx.globalCompositeOperation = "source-over";
      stars.forEach((s, i) => {
        const l = look[i], img = portraits.get(i), alpha = l.w * (1 - gone[i]) * Math.min(1, dim + l.g * 0.7);
        if (alpha < 0.01) return;
        ctx.globalAlpha = alpha;
        if (img && l.sr >= PORTRAIT_FROM) {
          // Cut round, the face kept in view (portraits have the head near the top).
          const r = pass > 0 ? l.sr : Math.max(PORTRAIT_SIZE, l.sr * 1.25);
          ctx.save(); ctx.beginPath(); ctx.arc(l.sx, l.sy, r, 0, 6.283); ctx.clip();
          const k = Math.max((r * 2) / img.naturalWidth, (r * 2) / img.naturalHeight), w = img.naturalWidth * k, h = img.naturalHeight * k;
          ctx.drawImage(img, l.sx - w / 2, l.sy - h / 2.6, w, h); ctx.restore();
          ctx.strokeStyle = colours[s.type]; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(l.sx, l.sy, r + 1, 0, 6.283); ctx.stroke();
        } else {
          ctx.fillStyle = colours[s.type]; ctx.beginPath(); ctx.arc(l.sx, l.sy, Math.max(1.4, l.sr), 0, 6.283); ctx.fill();
          if (dark && l.sr > 3) { ctx.globalAlpha = alpha * 0.5; ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(l.sx - l.sr * 0.25, l.sy - l.sr * 0.25, l.sr * 0.35, 0, 6.283); ctx.fill(); }
        }
      });
      // Names only for what is lit.
      ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.lineJoin = "round";
      ctx.font = `600 12.5px ${cssToken("font-ui")}`;
      stars.forEach((s, i) => {
        const l = look[i]; l.la += ((l.gt > 0.5 ? 1 : 0) - l.la) * (reduce ? 1 : 0.12);
        if (l.la < 0.03) return;
        ctx.globalAlpha = l.la; ctx.strokeStyle = colours.bg; ctx.lineWidth = 4; ctx.strokeText(s.label, l.sx, l.sy + l.sr + 4);
        ctx.fillStyle = colours.ink; ctx.fillText(s.label, l.sx, l.sy + l.sr + 4);
      });
      ctx.globalAlpha = 1;
      raf = requestAnimationFrame(frame);
    }

    theme(); resize();
    const sized = new ResizeObserver(resize); sized.observe(canvas);
    const themed = new MutationObserver(theme); themed.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    const scheme = matchMedia("(prefers-color-scheme: dark)"); scheme.addEventListener("change", theme);
    // Nobody sees a hidden tab: stop drawing it.
    const visible = () => { cancelAnimationFrame(raf); if (!document.hidden) { last = performance.now(); raf = requestAnimationFrame(frame); } };
    document.addEventListener("visibilitychange", visible);
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); sized.disconnect(); themed.disconnect(); scheme.removeEventListener("change", theme); document.removeEventListener("visibilitychange", visible); };
  });
</script>

<canvas bind:this={canvas} class:still={fromMap} class:away aria-hidden="true"></canvas>
<div class="veil" class:lit={anyLit} class:beckon={sky.beckon} class:passing={!!passage || away} aria-hidden="true"></div>

<style>
  canvas, .veil { position: fixed; inset: 0; width: 100vw; height: 100vh; z-index: -1; pointer-events: none; }
  canvas { animation: fade 1.2s var(--ease) both; }
  /* Clears the middle of the page for the heading and the search field, and lets the sky show at
     the sides. It thins out when something is lit, so the lit stars come through. */
  .veil { background: radial-gradient(ellipse 46% 40% at 50% 34%, var(--bg) 0%, color-mix(in srgb, var(--bg) 70%, transparent) 55%, transparent 100%),
      linear-gradient(to bottom, transparent 55%, color-mix(in srgb, var(--bg) 75%, transparent));
    transition: opacity var(--slow) var(--ease); }
  .veil.lit { opacity: 0.45; }
  .veil.beckon { opacity: 0.72; }
  /* On the way to or from the map the veil gives way, so the topics read as the map's. */
  .veil.passing { opacity: 0; transition-duration: var(--base); }
  canvas.still { animation: none; }
  canvas.away { opacity: 0; transition: opacity 450ms var(--ease); }
</style>
