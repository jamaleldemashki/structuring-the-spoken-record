<script lang="ts">
  // The passage from the home page into the map, taken by its entrance: words said in the episodes
  // float through the space, the names among them turn into the topics they name, the links the
  // map draws between those grow, and the camera moves in while the rest of the map appears around
  // them, until the picture is the map itself, which then takes over (App.svelte).
  //
  // One timeline (GENESIS.time in lib/genesis.ts), one canvas. The topics are born at the very
  // places the map will show them, seen from further back: the scene's camera scales the map's
  // places around the middle and closes in to scale 1, which is the map's own camera. What is
  // shown is chosen from the corpus (chooseScene); nothing is made up.
  //
  // Any press, key or wheel skips to the map. If the map has no places to give in time (it is still
  // being made), the words wait a little longer, then go, and the map comes in by itself.
  import { onMount, untrack } from "svelte";
  import { app } from "../lib/state.svelte.ts";
  import { mapPlaces, type Place } from "../lib/sky.svelte.ts";
  import { cssToken, typeStyle } from "../lib/entityStyle.ts";
  import { ease } from "../lib/motion.ts";
  import { chooseScene, GENESIS, unit } from "../lib/genesis.ts";

  let { onreveal, ondone }: { onreveal: () => void; ondone: () => void } = $props();

  let canvas: HTMLCanvasElement;
  const T = GENESIS.time;
  // The picture the way in leads to, as the map draws it (an exploration, a connection, the whole map
  // with or without a period), and what was asked for in it, so the scene starts from that and
  // turns into exactly what the map then shows. Before the map exists, the map's starting links.
  const links = untrack(() => mapPlaces.links?.() ?? app.edges);
  const shown = new Set(links.flatMap((ed) => [ed.source, ed.target]));
  const idx = untrack(() => app.idx!);
  const asked = untrack(() => {
    const sel = app.selection;
    if (app.path) return app.path.nodes;
    if (sel?.kind === "nopath") return [sel.from, sel.to];
    return app.mode === "focused" && app.steps[0] ? [app.steps[0].id] : [];
  });
  const scene = chooseScene(links, (id) => idx.entity.get(id), (id) => idx.passage.get(id), (id) => shown.has(id), GENESIS, asked);
  const seedAt = new Map(scene.seeds.map((s, i) => [s.id, i]));

  // Portraits: those of the topics born here, and of the larger nodes around them.
  const pictures = new Map<string, HTMLImageElement>();
  function picture(id: string, src: string | null) {
    if (!src || pictures.has(id)) return;
    const img = new Image(); img.decoding = "async"; img.src = src; pictures.set(id, img);
  }
  scene.seeds.forEach((s) => picture(s.id, s.image));
  const ready = (img?: HTMLImageElement) => !!img && img.complete && img.naturalWidth > 0;

  const clamp = (v: number) => Math.min(1, Math.max(0, v));
  const smooth = (v: number) => v * v * (3 - 2 * v);
  const backOut = (v: number) => 1 + 2.2 * (v - 1) ** 3 + 1.2 * (v - 1) ** 2;

  onMount(() => {
    const ctx = canvas.getContext("2d")!;
    let W = 0, H = 0, raf = 0, revealed = false, finished = false;
    let t0 = performance.now();
    // Places of the map (window coordinates), the middle of the map's layer, and how late they came.
    let places: Map<string, Place> | null = null, cx = 0, cy = 0, lag = 0;
    let rest: { id: string; p: Place; at: number; colour: string; ring: boolean }[] = [];
    let restLinks: { a: Place; b: Place; ia: number; ib: number; relation: boolean }[] = [];
    const font = { read: cssToken("font-read") || "serif", ui: cssToken("font-ui") || "sans-serif" };
    const ink = cssToken("ink"), bg = cssToken("bg"), rel = cssToken("edge-relation"), co = cssToken("edge-co");
    const colourOf = (type: string) => cssToken(typeStyle(type).token);
    const seedColour = scene.seeds.map((s) => colourOf(s.type));

    function resize() {
      const dpr = Math.min(2, devicePixelRatio || 1);
      W = canvas.clientWidth; H = canvas.clientHeight;
      canvas.width = W * dpr; canvas.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function takePlaces(now: number) {
      const got = mapPlaces.get?.() ?? null;
      if (!got || !scene.seeds.some((s) => got.has(s.id))) return;
      places = got;
      const layer = document.querySelector(".maplayer")?.getBoundingClientRect();
      cx = layer ? layer.left + layer.width / 2 : W / 2; cy = layer ? layer.top + layer.height / 2 : H / 2;
      // Late places push everything after the words back, so the words simply float a little longer.
      lag = Math.max(0, now - t0 - (T.converge - 120));
      // The rest of the map appears outwards from the topics born here.
      const born = scene.seeds.map((s) => got.get(s.id)).filter((p): p is Place => !!p);
      const mx = born.reduce((a, p) => a + p.x, 0) / born.length, my = born.reduce((a, p) => a + p.y, 0) / born.length;
      const others = [...got].filter(([id]) => !seedAt.has(id)).sort((a, b) => Math.hypot(a[1].x - mx, a[1].y - my) - Math.hypot(b[1].x - mx, b[1].y - my));
      rest = others.map(([id, p], i) => {
        const e = idx.entity.get(id), st = typeStyle(e?.type ?? "");
        if (p.r >= 6) picture(id, e?.image?.thumb ?? null);
        return { id, p, at: T.restIn + (i / Math.max(1, others.length)) * T.restSpread, colour: cssToken(st.token), ring: st.ring };
      });
      const restAt = new Map(rest.map((r, i) => [r.id, i]));
      const drawnHere = new Set(scene.links.map((l) => [scene.seeds[l.a].id, scene.seeds[l.b].id].sort().join("|")));
      restLinks = links.filter((ed) => got.has(ed.source) && got.has(ed.target) && !drawnHere.has([ed.source, ed.target].sort().join("|")))
        .map((ed) => ({ a: got.get(ed.source)!, b: got.get(ed.target)!, ia: restAt.get(ed.source) ?? -1 - seedAt.get(ed.source)!, ib: restAt.get(ed.target) ?? -1 - seedAt.get(ed.target)!, relation: ed.kind === "relation" }));
    }

    // Where a word floats at time t: the camera flies forward through the words, so near ones grow
    // and pass by, far ones stay small and faint.
    function flight(w: { x: number; y: number; z: number }, t: number) {
      const fly = 0.3 * Math.pow(Math.min(1, t / 2000), 1.6), d = w.z - fly;
      const s = 0.42 / Math.max(0.05, d);
      return { x: W / 2 + w.x * W * 0.62 * s, y: H / 2 + w.y * H * 0.55 * s, size: 24 * s, alpha: clamp((d - 0.1) / 0.15) * (0.4 + 0.55 * clamp((1.1 - w.z) / 0.75)) };
    }

    const k = (te: number) => GENESIS.cameraFrom + (1 - GENESIS.cameraFrom) * smooth(clamp((te - T.camera[0]) / (T.camera[1] - T.camera[0])));
    const view = (p: Place, kk: number) => ({ x: cx + (p.x - cx) * kk, y: cy + (p.y - cy) * kk, r: p.r * kk });
    const seedStart = (i: number) => T.converge + (i / Math.max(1, scene.seeds.length)) * T.convergeSpread;
    const birth = (i: number) => seedStart(i) + T.convergeFor * 0.7;

    function node(x: number, y: number, r: number, colour: string, img: HTMLImageElement | undefined, ring = false) {
      if (r <= 0.2) return;
      if (ready(img) && r >= 4) {
        ctx.save(); ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.clip();
        const s = Math.max((r * 2) / img!.naturalWidth, (r * 2) / img!.naturalHeight), w = img!.naturalWidth * s, h = img!.naturalHeight * s;
        ctx.drawImage(img!, x - w / 2, y - h / 2.6, w, h); ctx.restore();
        ctx.strokeStyle = colour; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(x, y, r + 0.75, 0, 6.283); ctx.stroke();
      } else if (ring) {
        ctx.fillStyle = bg; ctx.strokeStyle = colour; ctx.lineWidth = 1.6; ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.fill(); ctx.stroke();
      } else { ctx.fillStyle = colour; ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.fill(); }
    }

    function reveal(now: number) {
      if (revealed) return;
      revealed = true;
      // Skipping or giving up jumps the timeline to the moment the map takes over.
      if (now - t0 - lag < T.reveal) { t0 = now - T.reveal - lag; }
      onreveal();
    }

    function frame(now: number) {
      const t = now - t0;
      if (!places && t < T.waitForPlaces) takePlaces(now);
      if (!places && t >= T.waitForPlaces) reveal(now);
      const te = t - lag, kk = places ? k(te) : GENESIS.cameraFrom;
      if (places && te >= T.reveal) reveal(now);
      const fade = revealed ? 1 - clamp((te - T.reveal) / T.fadeOut) : 1;
      ctx.clearRect(0, 0, W, H);
      ctx.globalAlpha = 1;
      ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.lineJoin = "round";

      // The rest of the map's links and nodes, around the topics, as the camera closes in.
      const restAlpha = (i: number) => (i < 0 ? clamp((te - birth(-1 - i) - T.nodeFor) / 200) : ease(clamp((te - rest[i].at) / T.restFor)));
      if (places) {
        for (const l of restLinks) {
          const a = Math.min(restAlpha(l.ia), restAlpha(l.ib)) * 0.55 * fade;
          if (a < 0.02) continue;
          const p = view(l.a, kk), q = view(l.b, kk);
          ctx.globalAlpha = a; ctx.strokeStyle = l.relation ? rel : co; ctx.lineWidth = l.relation ? 1 : 0.7;
          ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(q.x, q.y); ctx.stroke();
        }
        rest.forEach((r, i) => {
          const a = restAlpha(i) * fade;
          if (a < 0.02) return;
          const v = view(r.p, kk);
          ctx.globalAlpha = a; node(v.x, v.y, v.r * (0.6 + 0.4 * a), r.colour, pictures.get(r.id), r.ring);
        });
        // The links between the topics born here grow from one end to the other.
        scene.links.forEach((l, j) => {
          const pa = places!.get(scene.seeds[l.a].id), pb = places!.get(scene.seeds[l.b].id);
          if (!pa || !pb) return;
          const start = Math.max(T.links + (j / Math.max(1, scene.links.length)) * T.linksSpread, birth(l.a), birth(l.b));
          const q = ease(clamp((te - start) / T.linkFor));
          if (q <= 0) return;
          const a = view(pa, kk), b = view(pb, kk);
          ctx.globalAlpha = 0.85 * fade; ctx.strokeStyle = l.relation ? rel : co; ctx.lineWidth = l.relation ? 1.3 : 0.9;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(a.x + (b.x - a.x) * q, a.y + (b.y - a.y) * q); ctx.stroke();
        });
      }

      // The words. Those that name a topic gather where it is born and become its name; the others
      // drift past and thin out once the topics are there.
      const drift = 1 - clamp((te - T.converge - 260) / 640);
      for (const w of scene.words) {
        const f = flight(w, t);
        const appear = ease(clamp((t - T.wordsIn - unit(w.text + w.x) * T.wordsInSpread) / 420));
        if (w.seed === null || !places || !places.has(scene.seeds[w.seed].id)) {
          const a = f.alpha * appear * (places ? drift : revealed ? fade : 1);
          if (a < 0.02 || f.size < 4) continue;
          ctx.globalAlpha = a; ctx.fillStyle = ink; ctx.font = `400 ${f.size.toFixed(1)}px ${font.read}`;
          ctx.fillText(w.text, f.x, f.y);
          continue;
        }
        const i = w.seed, s = scene.seeds[i], p = view(places.get(s.id)!, kk);
        const first = s.spoken[0] === w.text;
        const q = ease(clamp((te - seedStart(i) - (first ? 0 : 50)) / T.convergeFor));
        const to = { x: p.x, y: p.y + p.r + 10 };
        const x = f.x + (to.x - f.x) * q, y = f.y + (to.y - f.y) * q, size = f.size + (12 - f.size) * q;
        // Arrived, the spoken word gives way to the topic's name (the same if it was said so).
        const named = clamp((te - birth(i) - 120) / 260);
        const a = Math.max(f.alpha, q) * appear * (first ? 1 - (s.label === w.text ? 0 : named) : 1 - q) * fade;
        if (a > 0.02) {
          ctx.globalAlpha = a; ctx.font = `${q > 0.5 ? 600 : 400} ${size.toFixed(1)}px ${q > 0.5 ? font.ui : font.read}`;
          ctx.strokeStyle = bg; ctx.lineWidth = 4 * q; if (q > 0.3) ctx.strokeText(w.text, x, y);
          ctx.fillStyle = ink; ctx.fillText(w.text, x, y);
        }
        if (first && s.label !== w.text && named > 0) {
          ctx.globalAlpha = named * fade; ctx.font = `600 12px ${font.ui}`;
          ctx.strokeStyle = bg; ctx.lineWidth = 4; ctx.strokeText(s.label, to.x, to.y); ctx.fillStyle = ink; ctx.fillText(s.label, to.x, to.y);
        }
      }

      // The topics, born where their words gathered, at their place on the map.
      if (places) scene.seeds.forEach((s, i) => {
        const pl = places!.get(s.id);
        if (!pl) return;
        const g = clamp((te - birth(i)) / T.nodeFor);
        if (g <= 0) return;
        const v = view(pl, kk);
        ctx.globalAlpha = Math.min(1, g * 2) * fade;
        node(v.x, v.y, v.r * backOut(g), seedColour[i], pictures.get(s.id), typeStyle(s.type).ring);
      });

      ctx.globalAlpha = 1;
      if (revealed && fade <= 0) { if (!finished) { finished = true; ondone(); } return; }
      raf = requestAnimationFrame(frame);
    }

    // Any press, key or wheel: straight to the map.
    const skip = () => reveal(performance.now());
    const events = ["pointerdown", "keydown", "wheel"] as const;
    events.forEach((e) => window.addEventListener(e, skip, { capture: true, passive: true }));
    resize();
    const sized = new ResizeObserver(resize); sized.observe(canvas);
    t0 = performance.now();
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); sized.disconnect(); events.forEach((e) => window.removeEventListener(e, skip, { capture: true })); };
  });
</script>

<canvas bind:this={canvas} aria-hidden="true"></canvas>

<style>
  canvas { position: fixed; inset: 0; width: 100vw; height: 100vh; z-index: 0; pointer-events: none; }
</style>
