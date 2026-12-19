<script lang="ts">
  // Atlas: the concepts of the archive as a terrain, laid out by likeness in the build, with the
  // thinkers, schools and works among the ideas they are discussed with. Three modes over one
  // map that never moves between them: explore it, see its bridges, connect two things.
  import ViewControls from "../ViewControls.svelte";
  import { onMount } from "svelte";
  import { app } from "../../lib/state.svelte.ts";
  import { loadLens, type Atlas, type AtlasNode, type Lens } from "../../lib/discover/data.ts";
  import { AtlasGraph, connect, weight, type End, type LinkKind, type Path } from "../../lib/discover/atlas.ts";
  import { freeLabels, textWidth, type Box } from "../../lib/discover/layout.ts";
  import { label, open, portrait } from "../../lib/discover/names.ts";
  import { reducedMotion } from "../../lib/motion.ts";
  import { hideTip, showTip } from "../../lib/discover/tip.svelte.ts";
  import Evidence from "./Evidence.svelte";
  import Info from "./Info.svelte";
  import ViewHead from "./ViewHead.svelte";
  import Grip from "./Grip.svelte";
  import Picker from "./Picker.svelte";

  let { data }: { data: Atlas } = $props();
  const g = $derived(new AtlasGraph(data));
  const KIND = { c: "Concept", p: "Person", s: "School", w: "Work" } as const;
  const region = (r: number) => `var(--s${(r % 8) + 1})`;
  const bridges = $derived(new Set(data.bridges));

  type Mode = "explore" | "bridges" | "connect";
  let mode = $state<Mode>("explore");
  const sel = $derived(app.lensFocus && g.node(app.lensFocus) ? app.lensFocus : null);
  let focus = $state<string | null>(null);
  let territory = $state<number | null>(null);
  let period = $state(""), school = $state(""), said = $state(false);
  let from = $state<End | null>(null), to = $state<End | null>(null), chosenPath = $state(0);
  const paths = $derived<Path[]>(mode === "connect" && from && to ? connect(g, from, to) : []);
  const path = $derived(paths[chosenPath] ?? null);

  // Which of the other views know this topic, for the links between views.
  let elsewhere = $state<Partial<Record<Lens, Set<string>>>>({});
  onMount(() => {
    loadLens("fingerprints").then((d) => (elsewhere = { ...elsewhere, fingerprints: new Set(Object.keys(d.people)) })).catch(() => {});
    loadLens("time").then((d) => (elsewhere = { ...elsewhere, time: new Set(Object.keys(d.concepts)) })).catch(() => {});
    loadLens("genealogy").then((d) => (elsewhere = { ...elsewhere, genealogy: new Set(d.people.map((p) => p.id)) })).catch(() => {});
    loadLens("centuries").then((d) => (elsewhere = { ...elsewhere, centuries: new Set(d.people.map((p) => p.id)) })).catch(() => {});
    loadLens("table").then((d) => (elsewhere = { ...elsewhere, table: new Set(d.concepts.map((c) => c.id)) })).catch(() => {});
  });

  // The camera: a target that the view glides to, by the same rule as the map's zoom (a share of
  // the remaining way per second), so a slow frame makes a longer step and never a jolt.
  let W = $state(900), H = $state(600);
  const bounds = $derived.by(() => { const xs = data.nodes.map((n) => n.x), ys = data.nodes.map((n) => n.y); return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) }; });
  const k0 = $derived(Math.min(W / (bounds.x1 - bounds.x0 + 60), H / (bounds.y1 - bounds.y0 + 60)));
  let cam = $state({ k: 1, tx: 0, ty: 0 });
  let target = { k: 1, tx: 0, ty: 0 }, anchor: { x: number; y: number } | null = null, frame = 0, then = 0, placed = false;
  function glide(time: number) {
    const dt = Math.min(0.1, (time - then) / 1000); then = time;
    const e = reducedMotion() ? 1 : 1 - Math.exp(-dt * 5);
    const gap = Math.log(target.k / cam.k), k = cam.k * Math.exp(gap * e);
    let { tx, ty } = cam;
    if (anchor) { tx = anchor.x - ((anchor.x - tx) * k) / cam.k; ty = anchor.y - ((anchor.y - ty) * k) / cam.k; }
    else { tx += (target.tx - tx) * e; ty += (target.ty - ty) * e; }
    const done = Math.abs(gap) < 0.002 && Math.abs(target.tx - tx) < 0.5 && Math.abs(target.ty - ty) < 0.5;
    cam = done ? { ...target } : { k, tx, ty };
    frame = done ? 0 : requestAnimationFrame(glide);
    if (done) anchor = null;
  }
  const move = () => { if (!frame) { then = performance.now(); frame = requestAnimationFrame(glide); } };
  const clampK = (k: number) => Math.max(k0 * 0.8, Math.min(k0 * 14, k));
  function zoomAt(x: number, y: number, f: number) {
    const k = clampK(target.k * f);
    target = { k, tx: x - ((x - target.tx) * k) / target.k, ty: y - ((y - target.ty) * k) / target.k };
    anchor = { x, y }; move();
  }
  function fly(wx: number, wy: number, k: number) { anchor = null; target = { k, tx: W / 2 - wx * k, ty: H / 2 - wy * k }; move(); }
  const home = () => fly((bounds.x0 + bounds.x1) / 2, (bounds.y0 + bounds.y1) / 2, k0);
  /** Frames a set of marks, so a bridge or a path is seen whole. */
  function frameIds(ids: string[]) {
    const ns = ids.map((id) => g.node(id)).filter((n): n is AtlasNode => !!n);
    if (!ns.length) return;
    const xs = ns.map((n) => n.x), ys = ns.map((n) => n.y), m = W < 700 ? 40 : 90;
    const w = Math.max(80, Math.max(...xs) - Math.min(...xs)), h = Math.max(80, Math.max(...ys) - Math.min(...ys));
    fly((Math.max(...xs) + Math.min(...xs)) / 2, (Math.max(...ys) + Math.min(...ys)) / 2, Math.max(k0 * 0.9, Math.min(k0 * 5, Math.min((W - 2 * m) / w, (H - 2 * m) / h))));
  }
  $effect(() => {
    const k = k0;
    if (!placed && W > 100) { placed = true; const cx = (bounds.x0 + bounds.x1) / 2, cy = (bounds.y0 + bounds.y1) / 2; cam = target = { k, tx: W / 2 - cx * k, ty: H / 2 - cy * k }; }
  });
  onMount(() => () => cancelAnimationFrame(frame));

  let drag = $state<{ x: number; y: number; tx: number; ty: number; moved: number } | null>(null);
  // Two fingers pinch: the zoom follows their distance around the point between them.
  const pointers = new Map<number, { x: number; y: number }>();
  let pinch: { d: number; k: number; wx: number; wy: number } | null = null;
  const at = (e: { clientX: number; clientY: number }, el: Element) => { const b = el.getBoundingClientRect(); return { x: e.clientX - b.left, y: e.clientY - b.top }; };
  function down(e: PointerEvent) {
    if ((e.target as Element).closest(".float, .view-controls")) return;
    const el = e.currentTarget as Element;
    el.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, at(e, el));
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()], mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, k: cam.k, wx: (mx - cam.tx) / cam.k, wy: (my - cam.ty) / cam.k };
      drag = null; return;
    }
    drag = { x: e.clientX, y: e.clientY, tx: cam.tx, ty: cam.ty, moved: 0 };
  }
  function drift(e: PointerEvent) {
    if (pointers.has(e.pointerId)) pointers.set(e.pointerId, at(e, e.currentTarget as Element));
    if (pinch && pointers.size === 2) {
      const [a, b] = [...pointers.values()], mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      const k = clampK(pinch.k * (Math.hypot(a.x - b.x, a.y - b.y) || 1) / pinch.d);
      cancelAnimationFrame(frame); frame = 0; anchor = null;
      cam = target = { k, tx: mx - pinch.wx * k, ty: my - pinch.wy * k };
      return;
    }
    if (!drag) return;
    drag.moved = Math.max(drag.moved, Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y));
    if (drag.moved > 3) { cancelAnimationFrame(frame); frame = 0; anchor = null; cam = target = { k: cam.k, tx: drag.tx + e.clientX - drag.x, ty: drag.ty + e.clientY - drag.y }; }
  }
  function up(e: PointerEvent) {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    const click = drag && drag.moved <= 3;
    drag = null;
    if (!click) return;
    const hit = document.elementsFromPoint(e.clientX, e.clientY).map((el) => el.closest?.("[data-id], [data-region]")).find(Boolean) as HTMLElement | undefined;
    if (hit?.dataset.id) pick(hit.dataset.id);
    else if (hit?.dataset.region) pickRegion(+hit.dataset.region);
    else { app.lensFocus = null; territory = null; focus = null; }
  }
  function wheel(e: WheelEvent) {
    e.preventDefault();
    const p = at(e, e.currentTarget as Element);
    // A trackpad pinch arrives as a wheel with ctrl and small steps, so it gets a larger factor.
    zoomAt(p.x, p.y, Math.exp(-e.deltaY * (e.deltaMode === 1 ? 16 : 1) * (e.ctrlKey ? 0.01 : 0.0016)));
  }
  function key(e: KeyboardEvent) {
    const step = 0.2;
    if (e.key === "+" || e.key === "=") zoomAt(W / 2, H / 2, 1.6);
    else if (e.key === "-") zoomAt(W / 2, H / 2, 1 / 1.6);
    else if (e.key === "0") home();
    else if (e.key.startsWith("Arrow")) {
      const dx = e.key === "ArrowLeft" ? W * step : e.key === "ArrowRight" ? -W * step : 0, dy = e.key === "ArrowUp" ? H * step : e.key === "ArrowDown" ? -H * step : 0;
      anchor = null; target = { ...target, tx: target.tx + dx, ty: target.ty + dy }; move();
    } else return;
    e.preventDefault();
  }
  // The minimap: the whole map small, with the part in view; a click or drag moves the view there.
  const narrow = $derived(W < 600);
  const MW = $derived(narrow ? 100 : 168), MH = $derived(narrow ? 70 : 118);
  const mini = $derived.by(() => {
    const w = bounds.x1 - bounds.x0 || 1, h = bounds.y1 - bounds.y0 || 1, m = Math.min((MW - 12) / w, (MH - 12) / h);
    const ox = (MW - w * m) / 2 - bounds.x0 * m, oy = (MH - h * m) / 2 - bounds.y0 * m;
    return { m, ox, oy };
  });
  const view = $derived({ x0: -cam.tx / cam.k, y0: -cam.ty / cam.k, x1: (W - cam.tx) / cam.k, y1: (H - cam.ty) / cam.k });
  let miniDrag = false;
  function miniAt(e: PointerEvent) {
    const p = at(e, e.currentTarget as Element);
    fly((p.x - mini.ox) / mini.m, (p.y - mini.oy) / mini.m, target.k);
  }
  let layers = $state({ p: true, s: false, w: false });

  function pick(id: string) {
    hideTip();
    if (mode === "connect") {
      if (!from) { from = { kind: "mark", id }; chosenPath = 0; return; }
      if (!to) { to = { kind: "mark", id }; chosenPath = 0; return; }
      focus = id; return;
    }
    if (mode === "bridges" && !bridges.has(id) && sel && bridges.has(sel)) { focus = focus === id ? null : id; return; }
    app.lensFocus = id; territory = null; focus = null;
    const n = g.node(id)!;
    if (mode === "bridges" && bridges.has(id)) frameIds([id, ...g.sides(id).flatMap((x) => x[1])]);
    else frameIds([id, ...(n.near ?? []).slice(0, 6).map((x) => x[0]), ...(n.anchors ?? []).map((x) => x[0])]);
  }
  function pickRegion(r: number) {
    territory = r; app.lensFocus = null; focus = null;
    const t = data.regions[r];
    fly(t.x, t.y, Math.max(k0 * 2, Math.min(cam.k, k0 * 2.4)));
  }
  function setMode(m: Mode) {
    mode = m; focus = null;
    if (m === "bridges" && sel && !bridges.has(sel)) app.lensFocus = null;
    if (m === "connect") { territory = null; if (sel && !from) from = { kind: "mark", id: sel }; app.lensFocus = null; }
  }
  $effect(() => { if (path) frameIds(path.nodes); });

  const z = $derived(cam.k / k0);
  const level = $derived(z < 1.7 ? 1 : z < 3.2 ? 2 : 3);
  const grow = $derived(Math.min(1.7, Math.sqrt(z)));
  const sx = (n: { x: number }) => n.x * cam.k + cam.tx, sy = (n: { y: number }) => n.y * cam.k + cam.ty;
  const matches = (n: AtlasNode) => (!period || n.periods.includes(+period)) && (!school || n.id === school || n.schools.includes(school));
  const baseR = (n: AtlasNode) => (n.kind === "c" ? Math.min(11, 2.6 + Math.sqrt(n.passages) * 0.85) : n.kind === "p" ? Math.min(9, 3 + Math.sqrt(n.passages) * 0.55) : 3.6);

  const mainKind = (k: LinkKind[]): LinkKind => (k.includes("said") ? "said" : k.includes("together") ? "together" : "meaning");
  // What the current mode puts forward: the marks to keep bright, the links to draw, the territories to name.
  const emphasis = $derived.by(() => {
    const lit = new Set<string>(), links: { a: string; b: string; cls: string; w?: number; step?: string }[] = [], ends = new Set<string>(), terr = new Set<number>();
    const n = sel ? g.node(sel) : null;
    if (mode === "explore" && n) {
      lit.add(n.id);
      for (const [o] of n.near ?? []) { lit.add(o); links.push({ a: n.id, b: o, cls: "near" }); }
      for (const [o] of n.anchors ?? []) { lit.add(o); links.push({ a: n.id, b: o, cls: "anchor" }); }
    }
    if (mode === "bridges") {
      data.bridges.forEach((id) => lit.add(id));
      if (n && bridges.has(n.id)) for (const [r, ms] of g.sides(n.id, 6)) { terr.add(r); for (const m of ms) { lit.add(m); links.push({ a: n.id, b: m, cls: `con ${mainKind(g.kinds(n.id, m))}`, w: 2.4 }); } }
      else for (const id of data.bridges) for (const [, ms] of g.sides(id, 1)) if (ms[0]) links.push({ a: id, b: ms[0], cls: `con ${mainKind(g.kinds(id, ms[0]))} faint`, w: 1.6 });
    }
    if (mode === "connect") {
      for (const e of [from, to]) if (e?.kind === "region") terr.add(e.id); else if (e) { ends.add(e.id); lit.add(e.id); }
      paths.forEach((p, i) => {
        const on = i === chosenPath;
        for (let s = 1; s < p.nodes.length; s++) {
          const kind = mainKind(g.kinds(p.nodes[s - 1], p.nodes[s]));
          links.push({ a: p.nodes[s - 1], b: p.nodes[s], cls: `con ${kind}${on ? "" : " faint"}`, w: on ? 3 : 1.6, step: on && kind === "said" ? g.link(p.nodes[s - 1], p.nodes[s])?.stated[0]?.[1].replaceAll("_", " ") : undefined });
        }
        if (on) p.nodes.forEach((id) => { lit.add(id); terr.add(g.node(id)!.region); });
      });
    }
    const dim = (mode === "explore" && !!n) || mode === "bridges" || (mode === "connect" && paths.length > 0);
    return { lit, links, ends, terr, dim };
  });

  // People with a portrait are drawn as faces, so they read as people at every level.
  const hasFace = (n: AtlasNode) => n.kind === "p" && !!portrait(n.id) && n.passages >= 4;
  const radiusOf = (n: AtlasNode) => (hasFace(n) ? (level === 1 ? 9 : 12) * Math.min(1.3, grow) : baseR(n) * grow);
  /** Thinkers, schools and works are layers the reader switches; the emphasised stay whatever the layer. */
  const hidden = (n: AtlasNode) => n.kind !== "c" && n.id !== sel && !emphasis.lit.has(n.id) && (!layers[n.kind] || (level === 1 && n.passages < 15));
  const inTerritory = (n: AtlasNode) => territory == null || n.region === territory;

  // Region names, pushed apart; then the names of marks, the emphasised first, none over another.
  const regionSpots = $derived.by(() => {
    const placedBoxes: { x: number; y: number; w: number; h: number }[] = [], out = new Map<number, { x: number; y: number; w: number }>();
    const fs = level === 1 ? (narrow ? 13 : 17) : narrow ? 12 : 14, h = fs * 1.6 + 4;
    [...data.regions.keys()].sort((a, b) => data.regions[b].size - data.regions[a].size).forEach((i) => {
      const r = data.regions[i], w = textWidth(r.name, fs) * 1.04 + 30;
      // Chips stay inside the stage, so a territory near the edge keeps its whole name.
      let x = Math.min(Math.max(sx(r), w / 2 + 6), W - w / 2 - 6), y = sy(r);
      for (let t = 0; t < 12; t++) {
        const hit = placedBoxes.find((o) => Math.abs(o.x - x) < (o.w + w) / 2 && Math.abs(o.y - y) < (o.h + h) / 2);
        if (!hit) break;
        y = hit.y + (y >= hit.y ? 1 : -1) * ((hit.h + h) / 2 + 2);
      }
      placedBoxes.push({ x, y, w, h }); out.set(i, { x, y, w });
    });
    return { out, fs, boxes: placedBoxes };
  });
  const labelled = $derived.by(() => {
    const L = level, em = emphasis, min = L === 1 ? 22 : L === 2 ? 4 : 1;
    const want = data.nodes.filter((n) => matches(n) && !hidden(n) && (em.lit.has(n.id) || (!em.dim && inTerritory(n) && (n.kind === "c" ? n.passages >= min : L >= 2 && n.passages >= (L === 2 ? 10 : 2)))))
      .filter((n) => { const x = sx(n), y = sy(n); return x > -50 && x < W + 50 && y > -20 && y < H + 20; })
      .sort((a, b) => Number(em.lit.has(b.id)) - Number(em.lit.has(a.id)) || b.passages - a.passages);
    const taken: Box[] = L <= 2 ? regionSpots.boxes.map((b) => ({ x0: b.x - b.w / 2, x1: b.x + b.w / 2, y0: b.y - b.h / 2, y1: b.y + b.h / 2 })) : [];
    // Every visible mark is an obstacle too, so a name never lies across a dot or a picture.
    for (const n of data.nodes) { const rr = radiusOf(n); if (!hidden(n) && matches(n)) taken.push({ x0: sx(n) - rr, x1: sx(n) + rr, y0: sy(n) - rr, y1: sy(n) + rr }); }
    return new Set([...freeLabels(want, (n) => { const x = sx(n) + radiusOf(n) + 3, w = textWidth(label(n.id), n.kind === "c" && n.passages >= 12 ? 13 : 11.5); return { x0: x, x1: x + w, y0: sy(n) - 8, y1: sy(n) + 8 }; },
      (n) => n.id === sel || em.ends.has(n.id), taken)].map((n) => n.id));
  });
  const terrain = $derived(data.nodes.filter((n) => n.kind === "c"));
  const order = $derived([...data.nodes].sort((a, b) => a.passages - b.passages));
  const curve = (a: AtlasNode, b: AtlasNode, bend = 0.12) => {
    const x1 = sx(a), y1 = sy(a), x2 = sx(b), y2 = sy(b), mx = (x1 + x2) / 2 - (y2 - y1) * bend, my = (y1 + y2) / 2 + (x2 - x1) * bend;
    return { d: `M${x1},${y1}Q${mx},${my} ${x2},${y2}`, mx: (x1 + 2 * mx + x2) / 4, my: (y1 + 2 * my + y2) / 4 };
  };
  const saidLinks = $derived(said ? data.edges.filter((e) => e[6].length && matches(data.nodes[e[0]]) && matches(data.nodes[e[1]]) && (!sel || data.nodes[e[0]].id === sel || data.nodes[e[1]].id === sel)) : []);

  const schoolChoices = $derived.by(() => {
    const n = new Map<string, number>();
    for (const d of data.nodes) for (const s of d.schools) n.set(s, (n.get(s) ?? 0) + 1);
    return [...n].filter((x) => x[1] >= 5).sort((a, b) => b[1] - a[1]);
  });
  const findItems = $derived([...data.nodes].sort((a, b) => b.passages - a.passages).map((n) => ({ id: n.id, label: label(n.id), note: `${KIND[n.kind]} · ${n.passages}`, img: n.kind === "p" ? portrait(n.id) : undefined })));
  const endItems = $derived([
    ...data.regions.map((r, i) => ({ id: `r:${i}`, label: r.name, note: "Territory" })),
    ...data.groups.map((s) => ({ id: `g:${s.id}`, label: label(s.id), note: `School and what is named with it · ${s.members.length}` })),
    ...findItems.map((i) => ({ ...i, id: `n:${i.id}` }))]);
  const toEnd = (v: string): End => (v.startsWith("r:") ? { kind: "region", id: +v.slice(2) } : v.startsWith("g:") ? { kind: "group", id: v.slice(2) } : { kind: "mark", id: v.slice(2) });
  const endValue = (e: End | null) => (!e ? null : e.kind === "region" ? `r:${e.id}` : e.kind === "group" ? `g:${e.id}` : `n:${e.id}`);
  const endName = (e: End) => (e.kind === "region" ? data.regions[e.id].name : e.kind === "group" ? `${label(e.id)} and what is named with it` : label(e.id));
  const kindTag: Record<LinkKind, string> = { said: "said", together: "named together", meaning: "close in meaning" };
  const nearOnMap = (n: AtlasNode) => new Set(terrain.filter((o) => o !== n).map((o) => [o.id, (o.x - n.x) ** 2 + (o.y - n.y) ** 2] as const).sort((a, b) => a[1] - b[1]).slice(0, data.neighbours).map((x) => x[0]));
</script>

<ViewHead title="Atlas of ideas" dot="var(--bridge)" claim="Podcast structure, not history"
  summary="The concepts the podcast discusses as a landscape: concepts close in meaning lie together, territories are groups of mutual nearest neighbours, and thinkers stand among the ideas they are discussed with. Bridges shows what links territories that otherwise rarely meet; Connect finds supported paths between two things you choose. The map never moves between modes. Nearness and bridges describe the podcast, not historical influence.">
  {#snippet info()}
    <h4>Nearness</h4><p>Concepts lie close when they are alike: their names, what is said around them (each episode's average taken away) and how they are named together, laid out with t-SNE. On average {Math.round(data.kept * 100)}% of a concept's {data.neighbours} nearest stay among its {data.neighbours} nearest on the map{data.preservation?.by_chance != null ? ` (${Math.round(data.preservation.by_chance * 100)}% by chance)` : ""}.{#if data.preservation?.trustworthiness != null} Trustworthiness {data.preservation.trustworthiness} and continuity {data.preservation.continuity} (1 for a map that keeps every neighbourhood, about 0.5 for a random one): a concept placed near another is not always alike, and two alike ones are not always placed near. Read distances on the map as rough.{/if}</p>
    <h4>Others</h4><p>Thinkers, schools and works stand at the weighted middle of the concepts in their passages: near means discussed with the same ideas, not a historical connection.</p>
    <h4>Territories</h4><p>Communities of nearest neighbours (Louvain, resolution {data.resolution}), named by an area of philosophy only when one clearly leads.</p>
    <h4>Bridges</h4><p>Links spread over territories more than the number of passages predicts, in at least half of {data.configurations} ways of cutting the territories and weighting the links (top {data.top} in each). Two ways' top lists share {Math.round(data.overlap_configurations * 100)}%{#if data.overlap_betweenness != null}; a ranking by betweenness{data.betweenness?.method === "sampled" ? ` (estimated from ${data.betweenness.samples} sources)` : ""} shares {Math.round(data.overlap_betweenness * 100)}%{/if}.</p>
    <h4>Connect</h4><p>A step is a stated relation or {">"}= 2 passages together; hubs cost extra and broad terms are never steps; at most {data.connect.max_steps} steps. Paths are ranked by their weakest step.</p>
  {/snippet}
  <span class="seg" role="group" aria-label="Mode">
    {#each [["explore", "Explore"], ["bridges", "Bridges"], ["connect", "Connect"]] as const as [m, t]}<button aria-pressed={mode === m} onclick={() => setMode(m)}>{t}</button>{/each}
  </span>
  {#if mode === "connect"}
    <Picker items={endItems} value={endValue(from)} placeholder="From…" onpick={(v) => { from = toEnd(v); chosenPath = 0; }} width={190} />
    <span class="lens-key">to</span>
    <Picker items={endItems} value={endValue(to)} placeholder="To…" color="var(--hue-3)" onpick={(v) => { to = toEnd(v); chosenPath = 0; }} width={190} />
  {:else}
    <Picker items={findItems} value={sel} placeholder="Find a thinker or idea" onpick={pick} />
  {/if}
  <span class="group">
    <label class="field">Period <select bind:value={period}><option value="">All of history</option>{#each data.periods as p, k}<option value={String(k)}>{p}</option>{/each}</select></label>
    <label class="field">School <select bind:value={school}><option value="">Any</option>{#each schoolChoices as [s]}<option value={s}>{label(s)}</option>{/each}</select></label>
    <button class="toggle" aria-pressed={said} onclick={() => (said = !said)}><i></i>Said relations</button>
  </span>
</ViewHead>

<div class="lens-body">
  <!-- The stage takes the keys it names in its label (zoom, move, whole map), so it is focusable. -->
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div class="lens-stage atlas" class:dragging={!!drag} bind:clientWidth={W} bind:clientHeight={H} style:--mw="{MW}px"
    onpointerdown={down} onpointermove={drift} onpointerup={up} onpointercancel={up} onwheel={wheel} onkeydown={key} tabindex="0"
    ondblclick={(e) => { if (!(e.target as Element).closest(".float, .view-controls")) { const p = at(e, e.currentTarget); zoomAt(p.x, p.y, 2); } }}
    role="application" aria-label="Atlas of ideas. Plus and minus zoom, arrows move, 0 shows the whole map.">
    <svg class="lens-svg" viewBox="0 0 {W} {H}" aria-hidden="true">
      <defs>
        <filter id="atBlur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="22" /></filter>
        <clipPath id="atRound" clipPathUnits="objectBoundingBox"><circle cx=".5" cy=".5" r=".5" /></clipPath>
      </defs>
      <g transform="translate({cam.tx},{cam.ty}) scale({cam.k})" opacity={(level === 1 ? 1 : level === 2 ? 0.7 : 0.45) * (emphasis.dim ? 0.7 : 1)}>
        {#each data.regions as _, r}
          <g filter="url(#atBlur)" fill={region(r)} opacity={emphasis.terr.size && !emphasis.terr.has(r) ? 0.35 : 1} class="terrain">
            {#each terrain as n (n.id)}{#if n.region === r}<circle cx={n.x} cy={n.y} r="30" />{/if}{/each}
          </g>
        {/each}
      </g>
      {#each saidLinks as e}<path d={curve(data.nodes[e[0]], data.nodes[e[1]], 0.15).d} class="said-link" />{/each}
      {#each emphasis.links as l}
        {@const a = g.node(l.a)}{@const b = g.node(l.b)}
        {#if a && b}
          {@const c = curve(a, b)}
          <path d={c.d} class="link {l.cls}" stroke-width={(l.w ?? 1.4) + (focus && (l.a === focus || l.b === focus) ? 1.5 : 0)} />
          {#if l.step}<text x={c.mx} y={c.my - 6} text-anchor="middle" class="step">{l.step}</text>{/if}
        {/if}
      {/each}
      {#each order as n (n.id)}
        {#if !hidden(n)}
          {@const r = radiusOf(n)}
          {@const mix = Object.entries(n.membership).sort((a, b) => b[1] - a[1])}
          {@const face = hasFace(n)}
          <g class="mark {n.kind}" class:off={!matches(n)} class:dim={matches(n) && ((emphasis.dim && !emphasis.lit.has(n.id)) || !inTerritory(n))}
            class:sel={n.id === sel} class:end={emphasis.ends.has(n.id)} class:bridge={mode === "bridges" && bridges.has(n.id)} class:broad={n.broad}
            transform="translate({sx(n).toFixed(1)},{sy(n).toFixed(1)})" data-id={n.id} role="img" aria-label={label(n.id)}
            onpointerenter={(e) => showTip(e, label(n.id), `${KIND[n.kind]} · ${n.passages} passages`, data.regions[n.region].name, bridges.has(n.id) && "a bridge")} onpointerleave={hideTip}>
            <circle class="halo" r={r + 5} />
            {#if n.kind === "c"}
              <circle class="dot" {r} fill={region(n.region)} />
              {#if level >= 2 && mix.length > 1 && mix[0][1] < 0.6}<circle class="ring" r={r + 2.2} stroke={region(+mix[1][0])} />{/if}
            {:else if n.kind === "s"}<rect class="dot" x={-r} y={-r} width={2 * r} height={2 * r} transform="rotate(45)" />
            {:else if n.kind === "w"}<rect class="dot" x={-r} y={-r} width={2 * r} height={2 * r} rx="1.5" />
            {:else}
              <circle class="dot" {r} />
              {#if face}<image href={portrait(n.id)} x={-r} y={-r} width={2 * r} height={2 * r} clip-path="url(#atRound)" preserveAspectRatio="xMidYMin slice" />{/if}
            {/if}
          </g>
        {/if}
      {/each}
      <g class="names">
        {#each order as n (n.id)}{#if labelled.has(n.id)}
          <text x={sx(n) + radiusOf(n) + 4} y={sy(n) + 4} class:land={n.kind === "c" && n.passages >= 12} class:hl={emphasis.dim && emphasis.lit.has(n.id)} class:person={n.kind !== "c"}>{label(n.id)}</text>
        {/if}{/each}
      </g>
      {#if level <= 2}
        {#each data.regions as r, i}
          {@const spot = regionSpots.out.get(i)!}
          {@const fs = regionSpots.fs}
          {@const quiet = (territory != null && territory !== i) || (emphasis.terr.size > 0 && !emphasis.terr.has(i))}
          <g class="region" class:small={level === 2} data-region={i} opacity={quiet ? 0.3 : level === 1 ? 1 : 0.85}>
            <rect x={spot.x - spot.w / 2} y={spot.y - fs * 0.8} width={spot.w} height={fs * 1.6} rx={fs * 0.8} />
            <circle cx={spot.x - spot.w / 2 + 12} cy={spot.y} r="4" fill={region(i)} />
            <text x={spot.x - spot.w / 2 + 22} y={spot.y + fs * 0.34} style:font-size="{fs}px">{r.name}</text>
          </g>
        {/each}
      {/if}
    </svg>
    <div class="float mini">
      <svg width={MW} height={MH} role="presentation" onpointerdown={(e) => { miniDrag = true; (e.currentTarget as Element).setPointerCapture(e.pointerId); miniAt(e); }}
        onpointermove={(e) => miniDrag && miniAt(e)} onpointerup={() => (miniDrag = false)}>
        {#each terrain as n (n.id)}<circle cx={n.x * mini.m + mini.ox} cy={n.y * mini.m + mini.oy} r="1.6" fill={region(n.region)} />{/each}
        <rect x={Math.max(1, view.x0 * mini.m + mini.ox)} y={Math.max(1, view.y0 * mini.m + mini.oy)}
          width={Math.max(4, Math.min(MW - 2, view.x1 * mini.m + mini.ox) - Math.max(1, view.x0 * mini.m + mini.ox))}
          height={Math.max(4, Math.min(MH - 2, view.y1 * mini.m + mini.oy) - Math.max(1, view.y0 * mini.m + mini.oy))} class="mini-view" />
      </svg>
      <span class="mini-level">{["Landscape", "Places", "Detail"][level - 1]}</span>
    </div>
    <ViewControls zoom={{ zoomIn: () => zoomAt(W / 2, H / 2, 1.6), zoomOut: () => zoomAt(W / 2, H / 2, 1 / 1.6), home, homeLabel: "Whole map" }} />
    <div class="float key">
      {#if mode === "explore"}
        <span class="lens-key"><svg width="12" height="12"><circle cx="6" cy="6" r="5" fill="var(--s1)" /></svg>concept</span>
        <button class="lens-key layer" aria-pressed={layers.p} title="Show or hide thinkers" onclick={() => (layers.p = !layers.p)}><svg width="12" height="12"><circle cx="6" cy="6" r="4.5" class="kp" /></svg>thinkers</button>
        <button class="lens-key layer" aria-pressed={layers.s} title="Show or hide schools" onclick={() => (layers.s = !layers.s)}><svg width="12" height="12"><rect x="2" y="2" width="8" height="8" transform="rotate(45 6 6)" class="kp" /></svg>schools</button>
        <button class="lens-key layer" aria-pressed={layers.w} title="Show or hide works" onclick={() => (layers.w = !layers.w)}><svg width="12" height="12"><rect x="2" y="2" width="8" height="8" rx="1.5" class="kp" /></svg>works</button>
        <span class="lens-key"><svg width="14" height="14"><circle cx="7" cy="7" r="4" fill="var(--s1)" /><circle cx="7" cy="7" r="6" fill="none" stroke="var(--s2)" stroke-width="1.5" /></svg>between two territories</span>
      {:else}
        <span class="lens-key"><svg width="26" height="8"><path d="M1 4H25" class="link con said" stroke-width="2.4" /></svg>said</span>
        <span class="lens-key"><svg width="26" height="8"><path d="M1 4H25" class="link con together" stroke-width="2.4" /></svg>named together</span>
        <span class="lens-key"><svg width="26" height="8"><path d="M1 4H25" class="link con meaning" stroke-width="2.4" /></svg>close in meaning</span>
      {/if}
    </div>
  </div>
  <Grip name="atlas" empty={mode === "explore" && !sel && territory == null} />
  <aside class="lens-side">
    {#if mode === "connect"}
      {#if !from || !to}
        <p class="sub">Choose two ends above, or click two marks.</p>
      {:else}
        <h2>{endName(from)}</h2><p class="sub">to {endName(to)}</p>
        {#if !paths.length}<p class="warn">No path of {data.connect.max_steps} steps or fewer through the podcast's links.</p>
        {:else if paths[0].lenient}<p class="warn">Only weak paths: a step is named together once or weakly.</p>{/if}
        {#each paths as p, i}
          <button class="path" class:on={i === chosenPath} onclick={() => { chosenPath = i; focus = null; }}>
            <span>{#each p.nodes as id, m}{#if m}<em class="tag {mainKind(g.kinds(p.nodes[m - 1], id))}">{kindTag[mainKind(g.kinds(p.nodes[m - 1], id))]}</em>{/if}<b>{label(id)}</b>{/each}</span>
            <small class="lens-num">{p.nodes.length - 1} steps · {p.said} said · weakest {p.weakest.toFixed(1)}</small>
          </button>
        {/each}
        {#if path}
          <h3>Step by step</h3>
          {#each path.nodes.slice(1) as id, m}{@render linkEvidence(path.nodes[m], id)}{/each}
        {/if}
        <button class="btn quiet" onclick={() => { from = null; to = null; }}>Clear</button>
      {/if}
    {:else if sel && focus}
      <button class="btn quiet" onclick={() => (focus = null)}>← {label(sel)}</button>
      {@render linkEvidence(sel, focus)}
    {:else if sel}
      {@const n = g.node(sel)!}
      {@const mix = Object.entries(n.membership).sort((a, b) => b[1] - a[1])}
      <h2><button class="name" onclick={() => open(n.id)}>{label(n.id)}</button></h2>
      <p class="sub">{KIND[n.kind]} · <span class="lens-num">{n.passages}</span> passages · <button class="linkish" onclick={() => pickRegion(n.region)}>{data.regions[n.region].name}</button>{#if mix.length > 1 && mix[0][1] < 0.6}{" and "}<button class="linkish" onclick={() => pickRegion(+mix[1][0])}>{data.regions[+mix[1][0]].name}</button>{/if}</p>
      <div class="actions">
        <button class="btn ghost" onclick={() => { setMode("connect"); from = { kind: "mark", id: n.id }; to = null; }}>Connect from here</button>
        {#if elsewhere.table?.has(n.id)}<button class="btn ghost" onclick={() => app.discover("table", n.id)}>Philosophers' Table</button>{/if}
        {#if elsewhere.time?.has(n.id)}<button class="btn ghost" onclick={() => app.discover("time", n.id)}>Concepts in time</button>{/if}
        {#if elsewhere.fingerprints?.has(n.id)}<button class="btn ghost" onclick={() => app.discover("fingerprints", n.id)}>Fingerprint</button>{/if}
        {#if elsewhere.genealogy?.has(n.id)}<button class="btn ghost" onclick={() => app.discover("genealogy", n.id)}>Genealogy</button>{/if}
        {#if elsewhere.centuries?.has(n.id)}<button class="btn ghost" onclick={() => app.discover("centuries", n.id)}>Across centuries</button>{/if}
      </div>
      {#if bridges.has(n.id)}
        <h3>Bridge</h3>
        <div class="ind">
          <b class="lens-num">{n.participation.toFixed(2)}</b><span>spread over territories (0 = one)</span>
          <b class="lens-num">{n.beyond >= 0 ? "+" : ""}{n.beyond.toFixed(2)}</b><span>beyond what its passages predict</span>
          <b class="lens-num">{n.stability}/{data.configurations}</b><span>ways in which it is a top bridge</span>
          {#if n.betweenness_rank != null}<b class="lens-num">#{n.betweenness_rank}</b><span>betweenness, for comparison</span>{/if}
        </div>
        {#if n.broad}<p class="warn">A broad term: its spread may say little.</p>{/if}
        {#each g.sides(n.id, 3) as [r, ms]}
          <h3><i class="sw" style:background={region(r)}></i> {data.regions[r].name}</h3>
          {#each ms.slice(0, 2) as m}{@render linkEvidence(n.id, m)}{/each}
        {/each}
      {/if}
      {#if mode === "explore" || !bridges.has(n.id)}
        {#if n.near}
          {@const close = nearOnMap(n)}
          <h3>Most alike</h3>
          {#each n.near as [o, s, , , c]}<button class="lens-row" class:far={!close.has(o)} title={close.has(o) ? "" : "far apart on the flat map"} onclick={() => pick(o)}>{label(o)}<small>{s.toFixed(2)} · {c} together</small></button>{/each}
        {:else if n.anchors}
          <h3>Stands among</h3>
          {#each n.anchors as [o, w]}<button class="lens-row" onclick={() => pick(o)}>{label(o)}<small>{Math.round(w * 100)}%</small></button>{/each}
        {/if}
      {/if}
      <h3>Passages</h3>
      <Evidence passages={n.evidence} mark={[n.id]} />
    {:else if territory != null}
      {@const r = data.regions[territory]}
      {@const i = territory}
      <button class="btn quiet" onclick={() => (territory = null)}>← Back</button>
      <h2>{r.name}</h2>
      <p class="sub"><span class="lens-num">{r.size}</span> concepts</p>
      <div class="actions"><button class="btn ghost" onclick={() => { setMode("connect"); from = { kind: "region", id: i }; to = null; }}>Connect from here</button></div>
      <h3>Areas of its concepts</h3>
      <div class="mix">{#each Object.entries(r.areas) as [a, v]}<i style:flex={v} style:opacity={0.35 + v} title="{data.area_labels[a]} {Math.round(v * 100)}%"></i>{/each}</div>
      <p class="sub">{Object.entries(r.areas).slice(0, 4).map(([a, v]) => `${data.area_labels[a]} ${Math.round(v * 100)}%`).join(" · ")}</p>
      <h3>Landmarks</h3>
      {#each terrain.filter((n) => n.region === i).sort((a, b) => b.passages - a.passages).slice(0, 8) as n (n.id)}<button class="lens-row" onclick={() => pick(n.id)}>{label(n.id)}<small>{n.passages}</small></button>{/each}
      {#if data.subregions.some((s) => s.region === i)}
        <h3>Smaller places</h3>
        {#each data.subregions.filter((s) => s.region === i) as s}<p class="sub"><b>{s.name}</b>: {s.members.slice(1, 5).map(label).join(", ")}</p>{/each}
      {/if}
      <h3>Thinkers here</h3>
      {#each data.nodes.filter((n) => n.kind === "p" && n.region === i).sort((a, b) => b.passages - a.passages).slice(0, 10) as n (n.id)}<button class="lens-row" onclick={() => pick(n.id)}>{label(n.id)}<small>{n.passages}</small></button>{/each}
    {:else if mode === "bridges"}
      <h3>Bridges between territories</h3>
      {#each data.bridges as id (id)}
        {@const n = g.node(id)!}
        <button class="lens-row bridge-row" onclick={() => pick(id)}>
          <span>{label(id)}{#if n.broad}<em class="broad"> broad</em>{/if}<span class="sides">{#each n.sides.slice(0, 2) as [r]}<i class="sw" style:background={region(r)}></i>{data.regions[r].name} {/each}</span></span>
          <small>{n.stability}/{data.configurations}</small>
        </button>
      {/each}
    {/if}
  </aside>
</div>

{#snippet linkEvidence(a: string, b: string)}
  {@const L = g.link(a, b)}
  {@const kinds = g.kinds(a, b)}
  <div class="linkrow">
    <p><b>{label(a)}</b> and <b>{label(b)}</b> {#each kinds as k}<em class="tag {k}">{kindTag[k]}</em>{/each}</p>
    {#each L?.stated ?? [] as [subject, predicate, ev]}
      <p class="sub">{label(subject)} {predicate.replaceAll("_", " ")} {label(subject === a ? b : a)}</p>
      <Evidence passages={ev} mark={[a, b]} first={1} />
    {/each}
    {#if L?.n}
      <p class="sub">Named together in <span class="lens-num">{L.n}</span> passages from <span class="lens-num">{L.episodes}</span> episodes{L.pmi > 0 ? `, ${Math.exp(L.pmi).toFixed(1)}× chance` : ""}</p>
      {#if !L.stated.length}<Evidence passages={L.evidence} mark={[a, b]} first={1} />{/if}
    {/if}
    {#if g.meaning(a, b) != null}<p class="sub">Likeness on the map: <span class="lens-num">{g.meaning(a, b)!.toFixed(2)}</span></p>{/if}
    {#if !kinds.length}<p class="sub">No link between them.</p>{/if}
  </div>
{/snippet}

<style>
  /* The prototype's landscape: a rounder stage with a faint tint of the first hue, glass pieces floating on it. */
  .atlas { cursor: grab; touch-action: none; border-radius: 22px; background: radial-gradient(ellipse at 50% 40%, color-mix(in srgb, var(--bg) 80%, var(--hue-1) 4%), var(--bg)); }
  .atlas.dragging { cursor: grabbing; }
  .terrain { opacity: 0.32; }
  .region { cursor: pointer; }
  .region rect { fill: color-mix(in srgb, var(--surface) 88%, transparent); stroke: var(--line); }
  .region:hover rect { stroke: var(--ink-3); }
  .region text { font-family: var(--font-read) !important; font-weight: 600; fill: var(--ink) !important; letter-spacing: 0.01em; }
  /* The minimap in the bottom right: the bottom left is where every picture has its controls. */
  .mini { right: 12px; bottom: 12px; overflow: hidden; }
  .mini svg { display: block; cursor: pointer; }
  .mini-view { fill: color-mix(in srgb, var(--ink) 6%, transparent); stroke: var(--ink-2); stroke-width: 1.2; pointer-events: none; }
  .mini-level { position: absolute; left: 6px; bottom: 3px; font-size: 10px; color: var(--ink-3); letter-spacing: 0.05em; text-transform: uppercase; pointer-events: none; }
  .atlas:focus-visible { outline: none; box-shadow: 0 0 0 2px var(--accent) inset; }
  .layer { border: 1px solid transparent; background: none; padding: 1px 6px; border-radius: 999px; cursor: pointer; font: inherit; font-size: 12px; }
  .layer[aria-pressed="false"] { opacity: 0.45; text-decoration: line-through; }
  .layer:hover { border-color: var(--line); }
  svg .sub { font-size: 11.5px; font-style: italic; fill: var(--ink-3) !important; pointer-events: none; }
  .mark { cursor: pointer; transition: opacity var(--quick); }
  .mark .halo { fill: transparent; }
  .mark .dot { stroke: var(--surface); stroke-width: 1; }
  .mark.p .dot { fill: var(--surface); stroke: var(--ink-2); stroke-width: 1.4; }
  .mark.s .dot, .mark.w .dot { fill: var(--ink-2); }
  .mark .ring { fill: none; stroke-width: 1.6; }
  .mark.dim { opacity: 0.22; }
  .mark.off { opacity: 0.06; pointer-events: none; }
  .mark.sel .halo, .mark.end .halo { fill: none; stroke: var(--ink); stroke-width: 2; }
  .mark.bridge .halo { fill: none; stroke: var(--bridge); stroke-width: 2.2; }
  .mark.bridge.broad .halo { stroke-dasharray: 3 3; }
  .mark:hover .halo { fill: color-mix(in srgb, var(--ink) 10%, transparent); }
  .names text { font-size: 11.5px; fill: var(--ink-2) !important; paint-order: stroke; stroke: var(--surface); stroke-width: 3px; stroke-linejoin: round; pointer-events: none; }
  .names text.land { font-size: 13px; fill: var(--ink) !important; font-weight: 500; }
  .names text.person { font-style: italic; }
  .names text.hl { fill: var(--ink) !important; font-weight: 600; }
  .link { fill: none; stroke: var(--ink-2); opacity: 0.75; }
  .link.near { stroke: var(--ink-2); stroke-dasharray: 0; }
  .link.anchor { stroke: var(--hue-3); stroke-dasharray: 2 4; stroke-linecap: round; }
  .link.con { stroke: var(--bridge); opacity: 0.9; }
  .link.con.together { stroke-dasharray: 7 5; }
  .link.con.meaning { stroke-dasharray: 1.5 4; stroke-linecap: round; }
  .link.faint { opacity: 0.35; }
  .said-link { fill: none; stroke: var(--ink-2); stroke-width: 1; opacity: 0.35; }
  .step { font-size: 11px; fill: var(--bridge) !important; font-weight: 600; paint-order: stroke; stroke: var(--surface); stroke-width: 3px; }
  .float { position: absolute; z-index: 2; border-radius: 14px; border: 1px solid var(--line); background: var(--glass); backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px); box-shadow: var(--shadow-s); }
  /* The key sits where the prototype has its hint: in the middle, between the controls and the minimap. */
  .key { left: 58px; right: calc(var(--mw) + 24px); bottom: 12px; width: fit-content; margin-inline: auto; display: flex; flex-wrap: wrap; justify-content: center; gap: 4px 12px; padding: 5px 12px; font-size: 11.5px; }
  .kp { fill: var(--surface); stroke: var(--ink-2); stroke-width: 1.4; }
  .actions { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 4px; }
  .ind { display: grid; grid-template-columns: auto 1fr; gap: 3px 10px; align-items: baseline; font-size: 12.5px; }
  .ind span { color: var(--ink-3); }
  .warn { color: var(--hue-2); font-size: 12.5px; }
  .linkrow { border-top: 1px solid var(--line); padding: 8px 0; }
  .linkrow p { margin: 0 0 4px; }
  .tag { font-style: normal; font-size: 11px; border: 1px solid var(--line); border-radius: 999px; padding: 0 6px; margin: 0 4px; color: var(--ink-2); white-space: nowrap; }
  .tag.said { border-color: var(--bridge); color: var(--bridge); }
  .tag.meaning { border-style: dashed; }
  .path { display: grid; gap: 3px; width: 100%; text-align: left; border: 1px solid var(--line); border-radius: var(--radius-s); background: var(--surface); padding: 8px 10px; margin-bottom: 6px; cursor: pointer; font: inherit; color: var(--ink); }
  .path.on { border-color: var(--bridge); box-shadow: inset 3px 0 0 var(--bridge); }
  .path small { color: var(--ink-3); }
  .path b { font-weight: 600; }
  .sw { display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 4px; flex: none; }
  .bridge-row { align-items: flex-start; }
  .bridge-row .sides { display: block; font-size: 11.5px; color: var(--ink-3); }
  .broad { font-style: normal; font-size: 11px; color: var(--hue-2); }
  .lens-row.far { color: var(--hue-2); }
  .mix { display: flex; height: 10px; border-radius: 5px; overflow: hidden; gap: 1px; }
  .mix i { background: var(--ink-2); }
  .name { border: 0; background: none; padding: 0; font: inherit; color: inherit; cursor: pointer; text-align: left; text-decoration: underline; text-decoration-color: var(--line); text-underline-offset: 4px; }
  select { max-width: 170px; }
</style>
