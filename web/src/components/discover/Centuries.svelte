<script lang="ts">
  // Across centuries: everyone with known dates on one time line that zooms sideways. Arcs above the
  // line join two people, either named together in passages or related by what the podcast says;
  // one of the two at a time. Names hang below the line in rows, each on a leader to its dot.
  import ViewControls from "../ViewControls.svelte";
  import { onMount } from "svelte";
  import { app } from "../../lib/state.svelte.ts";
  import type { Centuries } from "../../lib/discover/data.ts";
  import { axisRange, labelRows, pairKey, partners, readableThreshold, riseArc, weakPairs } from "../../lib/discover/centuries.ts";
  import { textWidth } from "../../lib/discover/layout.ts";
  import { label, life, mentions, open, portrait } from "../../lib/discover/names.ts";
  import { reducedMotion } from "../../lib/motion.ts";
  import { hideTip, showTip } from "../../lib/discover/tip.svelte.ts";
  import { timeScale } from "../../lib/timeScale.ts";
  import Evidence from "./Evidence.svelte";
  import Info from "./Info.svelte";
  import ViewHead from "./ViewHead.svelte";
  import Grip from "./Grip.svelte";
  import Picker from "./Picker.svelte";

  let { data }: { data: Centuries } = $props();
  type Mode = "together" | "said";
  let mode = $state<Mode>("together");
  let minSet = $state<number | null>(null);
  const firstMin = $derived(readableThreshold(data.together.map((t) => t.n)));
  const min = $derived(minSet ?? firstMin);
  const maxN = $derived(Math.max(...data.together.map((t) => t.n)));
  let pointed = $state<string | null>(null);
  type Chosen = { kind: "pair"; a: string; b: string } | { kind: "said"; i: number } | null;
  let chosen = $state<Chosen>(null);
  const person = $derived(app.lensFocus && data.people.some((p) => p.id === app.lensFocus) ? app.lensFocus : null);
  const byId = $derived(new Map(data.people.map((p) => [p.id, p])));

  // Geometry: the plot, the names under it, the ticks, and the overview strip at the bottom.
  let W = $state(900), H = $state(560);
  const pad = 28, OV = 46, ROW = 16;
  const inner = $derived(Math.max(100, W - 2 * pad));
  // The line sits low, as in the prototype, so the arcs have most of the height; it leaves room for
  // eight rows of names below it.
  const base = $derived(Math.round(Math.max((H - OV - 26) * 0.5, Math.min((H - OV - 26) * 0.68, H - OV - 26 - 30 - 8 * ROW - 8))));
  const rows = $derived(Math.max(1, Math.floor((H - OV - 34 - (base + 18)) / ROW)));
  const middles = $derived(data.people.map((p) => p.middle));
  const range = $derived(axisRange(middles));
  const scale1 = $derived(timeScale(middles, inner, range, 40));
  /** Position on the unzoomed axis; years beyond the range sit at its very end, behind a break. */
  const at1 = (year: number) => (year < range[0] ? scale1.height(scale1.lo) : year > range[1] ? scale1.height(scale1.hi) : scale1.height(year));
  const outside = $derived({ before: data.people.some((p) => p.middle < range[0]), after: data.people.some((p) => p.middle > range[1]) });

  // The camera: zoom k and shift tx along the axis, glided to a target in time, never by frames.
  let cam = $state({ k: 1, tx: 0 });
  let target = { k: 1, tx: 0 }, anchor: { px: number; b: number } | null = null, frame = 0, then = 0;
  const K_MAX = 30;
  const clampT = (t: { k: number; tx: number }) => { const k = Math.max(1, Math.min(K_MAX, t.k)); return { k, tx: Math.min(0, Math.max(inner * (1 - k), t.tx)) }; };
  function glide(time: number) {
    const dt = Math.min(0.1, (time - then) / 1000); then = time;
    const e = reducedMotion() ? 1 : 1 - Math.exp(-dt * 7);
    const gap = Math.log(target.k / cam.k), k = cam.k * Math.exp(gap * e);
    const tx = anchor ? anchor.px - pad - anchor.b * k : cam.tx + (target.tx - cam.tx) * e;
    const done = Math.abs(gap) < 0.002 && Math.abs(target.tx - tx) < 0.5;
    cam = done ? { ...target } : clampT({ k, tx });
    if (done) anchor = null;
    frame = done ? 0 : requestAnimationFrame(glide);
  }
  const move = () => { if (!frame) { then = performance.now(); frame = requestAnimationFrame(glide); } };
  function zoomAt(px: number, f: number) {
    const b = (px - pad - target.tx) / target.k;
    target = clampT({ k: target.k * f, tx: px - pad - b * target.k * f });
    anchor = { px, b }; move();
  }
  function panBy(dx: number) { anchor = null; target = clampT({ k: target.k, tx: target.tx + dx }); move(); }
  function centreOn(b: number, k = target.k) { anchor = null; target = clampT({ k, tx: inner / 2 - b * k }); move(); }
  const fit = () => { anchor = null; target = { k: 1, tx: 0 }; move(); };
  onMount(() => () => cancelAnimationFrame(frame));

  const sx = (year: number) => pad + cam.tx + cam.k * at1(year);
  const scaleK = $derived(timeScale(middles, inner * cam.k, range, 72));
  const ticks = $derived(scaleK.ticks.map((t) => ({ ...t, x: pad + cam.tx + t.y })).filter((t) => t.x > pad - 2 && t.x < W - pad + 2)
    .reduce<{ x: number; label: string }[]>((kept, t) => { const l = kept.at(-1); if (!l || t.x - l.x > (textWidth(l.label, 11) + textWidth(t.label, 11)) / 2 + 12) kept.push(t); return kept; }, []));

  // What is drawn: the arcs of the mode (all of a chosen person's, else those over the threshold).
  const focus = $derived(pointed ?? person);
  // The figures of the bar, over every pair named together.
  const figures = $derived.by(() => {
    const mid = new Map(data.people.map((p) => [p.id, p.middle]));
    const gaps = data.together.map((t) => Math.abs((mid.get(t.a) ?? 0) - (mid.get(t.b) ?? 0))).sort((x, y) => x - y);
    return { far: gaps.length ? Math.round((100 * gaps.filter((g) => g > 500).length) / gaps.length) : 0, median: gaps.length ? Math.round(gaps[Math.floor(gaps.length / 2)]) : 0 };
  });
  // A person's own arcs leave out the weak pairs, as normal exploration does, unless the filters include them.
  const weak = $derived(app.ds && app.idx && !app.filters?.weak
    ? weakPairs(app.ds.edges, (p) => app.idx!.passage.get(p)?.episode_id, app.ds.site.contextual) : new Set<string>());
  const pairs = $derived(person ? data.together.filter((t) => (t.a === person || t.b === person) && !weak.has(pairKey(t.a, t.b)))
    : data.together.filter((t) => t.n >= min));
  const leftOut = $derived(person ? data.together.filter((t) => (t.a === person || t.b === person) && weak.has(pairKey(t.a, t.b))).length : 0);
  const saids = $derived(data.said.map((s, i) => ({ s, i })).filter(({ s }) => byId.has(s.a) && byId.has(s.b) && (!person || s.a === person || s.b === person)));
  const weight = $derived.by(() => {
    const w = new Map<string, number>();
    if (mode === "together") for (const t of pairs) { w.set(t.a, (w.get(t.a) ?? 0) + t.n); w.set(t.b, (w.get(t.b) ?? 0) + t.n); }
    else for (const { s } of saids) { w.set(s.a, (w.get(s.a) ?? 0) + 1); w.set(s.b, (w.get(s.b) ?? 0) + 1); }
    return w;
  });
  const near = $derived.by(() => {
    if (!focus) return null;
    const s = new Set([focus]);
    if (mode === "together") for (const t of pairs) { if (t.a === focus || t.b === focus) { s.add(t.a); s.add(t.b); } }
    else for (const { s: r } of saids) if (r.a === focus || r.b === focus) { s.add(r.a); s.add(r.b); }
    return s;
  });
  const lit = (a: string, b: string) => !!pointed && (a === pointed || b === pointed);
  const radius = (id: string) => faces.get(id) ?? 2.6 + Math.min(3.6, Math.sqrt(mentions(id)) * 0.24);
  // The prototype shows the most connected people of the shown arcs by their portrait, sized by their
  // weight. A face is left out where a larger one already stands, so faces never cover each other.
  const faces = $derived.by(() => {
    const out = new Map<string, number>(), taken: [number, number][] = [];
    const top = Math.max(1, ...weight.values());
    for (const [id, w] of [...weight].sort((a, b) => b[1] - a[1] || mentions(b[0]) - mentions(a[0]))) {
      if (out.size >= 14 || !portrait(id) || !byId.has(id)) continue;
      const r = Math.round(9 + 7 * Math.sqrt(w / top)), x = sx(byId.get(id)!.middle);
      if (x < pad - 4 || x > W - pad + 4 || taken.some(([x2, r2]) => Math.abs(x - x2) < r + r2 + 2)) continue;
      out.set(id, r); taken.push([x, r]);
    }
    return out;
  });
  // Behind the strong arcs, every other pair as a faint thread, so the whole conversation stays in view.
  const faint = $derived(mode === "together" && !person ? data.together.filter((t) => t.n < min && byId.has(t.a) && byId.has(t.b)) : []);
  const reach = $derived(W * 0.3), room = $derived(base - 28);

  // Names: the chosen person first, then the people of the shown arcs by their weight, then by mentions.
  const named = $derived.by(() => {
    const visible = data.people.filter((p) => { const x = sx(p.middle); return x >= pad - 4 && x <= W - pad + 4; });
    const order = visible.sort((a, b) => Number(b.id === person) - Number(a.id === person) || (weight.get(b.id) ?? 0) - (weight.get(a.id) ?? 0) || mentions(b.id) - mentions(a.id));
    // Zoomed out, only the people of the shown arcs may take a crowded row; zoomed in, everyone.
    return labelRows(order, (p) => sx(p.middle), (p) => textWidth(label(p.id), 11.5), rows,
      { loose: (p) => cam.k >= 2.5 || weight.has(p.id) || p.id === person, bounds: [pad - 10, W - pad + 10] });
  });

  // Gestures: wheel and pinch zoom at the pointer, drag pans, double click zooms in.
  const pointers = new Map<number, number>();
  let drag = $state<{ x: number; tx: number; moved: number } | null>(null);
  let pinch: { d: number; k: number; mid: number } | null = null;
  const local = (e: { clientX: number }, el: Element) => e.clientX - el.getBoundingClientRect().left;
  function wheel(e: WheelEvent) {
    e.preventDefault();
    const el = e.currentTarget as Element;
    if (!e.ctrlKey && Math.abs(e.deltaX) > Math.abs(e.deltaY)) return panBy(-e.deltaX);
    zoomAt(local(e, el), Math.exp(-e.deltaY * (e.deltaMode === 1 ? 16 : 1) * (e.ctrlKey ? 0.01 : 0.0016)));
  }
  function down(e: PointerEvent) {
    if ((e.target as Element).closest(".float, .overview, .view-controls")) return;
    const el = e.currentTarget as Element;
    el.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, local(e, el));
    if (pointers.size === 2) { const [a, b] = [...pointers.values()]; pinch = { d: Math.abs(a - b) || 1, k: cam.k, mid: (a + b) / 2 }; drag = null; }
    else drag = { x: e.clientX, tx: cam.tx, moved: 0 };
  }
  function drift(e: PointerEvent) {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, local(e, e.currentTarget as Element));
    if (pinch && pointers.size === 2) {
      const [a, b] = [...pointers.values()], f = (Math.abs(a - b) || 1) / pinch.d;
      const bm = (pinch.mid - pad - cam.tx) / cam.k;
      cancelAnimationFrame(frame); frame = 0; anchor = null;
      cam = target = clampT({ k: pinch.k * f, tx: pinch.mid - pad - bm * pinch.k * f });
      return;
    }
    if (!drag) return;
    drag.moved = Math.max(drag.moved, Math.abs(e.clientX - drag.x));
    if (drag.moved > 3) { cancelAnimationFrame(frame); frame = 0; anchor = null; cam = target = clampT({ k: cam.k, tx: drag.tx + e.clientX - drag.x }); }
  }
  function up(e: PointerEvent) {
    if (!pointers.has(e.pointerId)) return;
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    const click = drag && drag.moved <= 3;
    drag = null;
    if (!click) return;
    const hit = (document.elementFromPoint(e.clientX, e.clientY) as Element | null)?.closest("[data-person], [data-pair], [data-said]") as HTMLElement | null;
    if (hit?.dataset.person) { chosen = null; app.lensFocus = hit.dataset.person; }
    else if (hit?.dataset.pair) { const [a, b] = hit.dataset.pair.split("|"); chosen = { kind: "pair", a, b }; }
    else if (hit?.dataset.said) chosen = { kind: "said", i: +hit.dataset.said };
    else { chosen = null; app.lensFocus = null; }
  }
  function key(e: KeyboardEvent) {
    const c = pad + inner / 2;
    if (e.key === "+" || e.key === "=") zoomAt(c, 1.6);
    else if (e.key === "-") zoomAt(c, 1 / 1.6);
    else if (e.key === "ArrowLeft") panBy(inner * 0.2);
    else if (e.key === "ArrowRight") panBy(-inner * 0.2);
    else if (e.key === "0") fit();
    else return;
    e.preventDefault();
  }
  // Choosing a person brings them into view when they are off screen.
  $effect(() => {
    const p = person ? byId.get(person) : null;
    if (!p) return;
    const x = pad + target.tx + target.k * at1(p.middle);
    if (x < pad || x > W - pad) centreOn(at1(p.middle));
  });

  // Finding a person by name: the camera glides to them and zooms in until their century is spread
  // out, and a ring pulses around them twice (keyed by `found`, so choosing again plays it again).
  const FOUND_ZOOM = 6;
  let found = $state(0);
  const people = $derived([...data.people].sort((a, b) => mentions(b.id) - mentions(a.id) || label(a.id).localeCompare(label(b.id)))
    .map((p) => ({ id: p.id, label: label(p.id), note: life(p.id), img: portrait(p.id) })));
  function findPerson(id: string) {
    const p = byId.get(id);
    if (!p) return;
    chosen = null; app.lensFocus = id; found++;
    centreOn(at1(p.middle), Math.max(target.k, FOUND_ZOOM));
  }

  // The overview strip: the whole axis, with the part in view as a window that can be dragged.
  const ovY = $derived(H - OV / 2 - 2);
  const win = $derived({ x0: pad + Math.max(0, -cam.tx / cam.k), x1: pad + Math.min(inner, (inner - cam.tx) / cam.k) });
  let ovDrag = false;
  function ovAt(e: PointerEvent) { centreOn(Math.max(0, Math.min(inner, local(e, (e.currentTarget as Element).closest(".lens-stage")!) - pad))); }

  const pairOf = (c: { a: string; b: string }) => data.together.find((x) => x.a === c.a && x.b === c.b)!;
  const apart = (a: string, b: string) => Math.round(Math.abs(byId.get(a)!.middle - byId.get(b)!.middle));
</script>

<ViewHead title="A conversation across centuries" dot={mode === "together" ? "var(--hue-1)" : "var(--ink-2)"} claim={mode === "together" ? "Named together, not influence" : "Said in the podcast, checked against the passage"}
  summary="Every person with known dates, placed by when they lived. An arc joins two people the podcast discusses in the same passages, or, in the second mode, two between whom it states a relation; the higher the arc, the further apart they lived. Zoom into a century to tell its people apart; click an arc for the passages.">
  {#snippet info()}
    <h4>Placement</h4><p>Each person with a lifetime from Wikidata, at the middle of their life. The axis gives crowded centuries more room; its ticks are at true years. A person far before or after everyone else stands at the end of the axis behind a break (//).</p>
    <h4>Named together</h4><p>Two people named in the same passages; the arc's width grows with the number of passages. Statistical, not a statement of the podcast. The first view shows the strongest pairs, at most 40. One person's arcs leave out the pairs named only once, several sentences apart, unless the filters include weak associations.</p>
    <h4>Said in the podcast</h4><p>Relations the podcast states between them, checked against the passage (NLI) and after the merge against both lifetimes and what the sentence does (a comparison or an example states nothing).</p>
    <h4>Reading it</h4><p>Scroll or pinch to zoom into a century, drag to move, double click to zoom in, 0 for the whole axis. The strip below shows where you are.</p>
    <h4>Not shown</h4><p>{data.undated} people without known dates.</p>
  {/snippet}
  <span class="seg" role="group" aria-label="Arcs">
    <button aria-pressed={mode === "together"} onclick={() => (mode = "together")}>Named together</button>
    <button aria-pressed={mode === "said"} onclick={() => (mode = "said")}>Said in the podcast</button>
  </span>
  {#if mode === "together"}
    <!-- The threshold and what it leaves, read as one phrase. -->
    <label class="group lens-key threshold">At least <input type="range" min="1" max={Math.min(12, maxN)} value={min} disabled={!!person} oninput={(e) => (minSet = +e.currentTarget.value)} aria-label="Shared passages at least" />
      <span><b class="lens-num">{min}</b> shared passages, <b class="lens-num">{pairs.length}</b> pairs</span></label>
  {/if}
  <span class="grow"></span>
  <Picker items={people} value={person} placeholder="Find a person" width={230} onpick={findPerson} />
</ViewHead>

<div class="lens-body">
  <!-- The stage takes the keys it names in its label (zoom, move, whole axis), so it is focusable. -->
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div class="lens-stage centuries" class:dragging={!!drag && drag.moved > 3} bind:clientWidth={W} bind:clientHeight={H} role="application" aria-label="People by when they lived. Plus and minus zoom, arrows move, 0 shows the whole axis." tabindex="0"
    onwheel={wheel} onpointerdown={down} onpointermove={drift} onpointerup={up} onpointercancel={up} ondblclick={(e) => zoomAt(local(e, e.currentTarget), 2)} onkeydown={key}
    onpointerleave={() => { pointed = null; hideTip(); }}>
    <svg class="lens-svg" viewBox="0 0 {W} {H}" aria-hidden="true">
      <defs><clipPath id="cc-plot"><rect x={pad - 8} y="0" width={inner + 16} height={H - OV - 2} /></clipPath></defs>
      <g clip-path="url(#cc-plot)">
        {#each ticks as t}<line x1={t.x} x2={t.x} y1="14" y2={base} class="tick" /><text x={t.x} y={H - OV - 10} text-anchor="middle" class="tick-label">{t.label}</text>{/each}
        <line x1={pad} x2={W - pad} y1={base} y2={base} class="base" />
        {#if outside.before}<text x={(sx(range[0]) + sx(scale1.lo - 1)) / 2} y={base + 4} text-anchor="middle" class="break">//</text>{/if}
        {#if outside.after}<text x={(sx(range[1]) + sx(scale1.hi + 1)) / 2} y={base + 4} text-anchor="middle" class="break">//</text>{/if}
        {#if person && byId.get(person)?.start != null && byId.get(person)?.end != null}
          {@const p = byId.get(person)!}
          <rect class="life" x={sx(p.start!)} y={base - 4} width={Math.max(4, sx(p.end!) - sx(p.start!))} height="8" rx="4" />
        {/if}
        <g class="faint">{#each faint as t (t.a + t.b)}<path d={riseArc(sx(byId.get(t.a)!.middle), sx(byId.get(t.b)!.middle), base, room, reach)} />{/each}</g>
        <g class:dim={!!pointed}>
          {#if mode === "together"}
            {#each [...pairs].sort((a, b) => a.n - b.n) as t (t.a + t.b)}
              {@const d = riseArc(sx(byId.get(t.a)!.middle), sx(byId.get(t.b)!.middle), base, room, reach)}
              <path {d} class="arc together" class:lit={lit(t.a, t.b)} stroke-width={(0.8 + Math.sqrt(t.n) * 0.6).toFixed(2)} opacity={Math.min(0.85, 0.28 + t.n * 0.04)} />
              <path {d} class="hit" data-pair="{t.a}|{t.b}" role="presentation"
                onpointermove={(e) => showTip(e, `${label(t.a)} and ${label(t.b)}`, `${t.n} passage${t.n > 1 ? "s" : ""} together`, `${apart(t.a, t.b)} years apart`)} onpointerleave={hideTip} />
            {/each}
          {:else}
            {#each saids as { s, i } (i)}
              {@const d = riseArc(sx(byId.get(s.a)!.middle), sx(byId.get(s.b)!.middle), base, room, reach)}
              <path {d} class="arc {s.kind}" class:lit={lit(s.a, s.b)} />
              <path {d} class="hit" data-said={i} role="presentation" onpointermove={(e) => showTip(e, `${label(s.a)} ${s.label} ${label(s.b)}`, `${apart(s.a, s.b)} years apart`)} onpointerleave={hideTip} />
            {/each}
          {/if}
        </g>
        {#each data.people as p (p.id)}
          {@const x = sx(p.middle)}
          <circle cx={x} cy={base} r={radius(p.id) + 4} class="dot-hit" data-person={p.id} role="presentation"
            onpointerenter={(e) => { pointed = p.id; showTip(e, label(p.id), life(p.id), `${mentions(p.id)} mentions`); }} onpointerleave={() => { pointed = null; hideTip(); }} />
          {#if faces.has(p.id)}
            {@const r = faces.get(p.id)!}
            <g class="face" class:sel={p.id === person} class:faded={!!near && !near.has(p.id)} pointer-events="none">
              <clipPath id="cf-{p.id}"><circle cx={x} cy={base} {r} /></clipPath>
              <circle cx={x} cy={base} r={r + 2} class="ring" />
              <image href={portrait(p.id)} x={x - r} y={base - r} width={r * 2} height={r * 2} preserveAspectRatio="xMidYMin slice" clip-path="url(#cf-{p.id})" />
            </g>
          {:else}
            <circle cx={x} cy={base} r={radius(p.id)} class="dot" class:on={weight.has(p.id)} class:sel={p.id === person} class:faded={!!near && !near.has(p.id)} pointer-events="none" />
          {/if}
        {/each}
        {#if person && byId.has(person)}
          {@const x = sx(byId.get(person)!.middle)}
          {#key found}<circle cx={x} cy={base} r={radius(person) + 6} class="locate" pointer-events="none" />{/key}
        {/if}
        {#each [...named] as [p, { row, anchor }] (p.id)}
          {@const x = sx(p.middle)}
          {@const y = base + 30 + row * ROW}
          <line x1={x} x2={x} y1={base + radius(p.id) + 2} y2={y - 11} class="leader" class:faded={!!near && !near.has(p.id)} />
          <text x={x + (anchor === "start" ? -3 : anchor === "end" ? 3 : 0)} {y} text-anchor={anchor} class="name-label" class:on={weight.has(p.id)} class:strong={p.id === person || p.id === pointed} class:faded={!!near && !near.has(p.id)}
            data-person={p.id}>{label(p.id)}</text>
        {/each}
      </g>
      <g class="overview" role="presentation" onpointerdown={(e) => { e.stopPropagation(); ovDrag = true; (e.currentTarget as Element).setPointerCapture(e.pointerId); ovAt(e); }}
        onpointermove={(e) => ovDrag && ovAt(e)} onpointerup={() => (ovDrag = false)}>
        <rect x={pad - 8} y={H - OV} width={inner + 16} height={OV - 4} rx="8" class="ov-bg" />
        <line x1={pad} x2={W - pad} y1={ovY} y2={ovY} class="ov-line" />
        {#each data.people as p (p.id)}<line x1={pad + at1(p.middle)} x2={pad + at1(p.middle)} y1={ovY - 6} y2={ovY + 6} class="ov-tick" class:on={weight.has(p.id)} />{/each}
        {#each scale1.ticks.reduce<typeof scale1.ticks>((kept, t) => { const l = kept.at(-1); if (!l || t.y - l.y > (textWidth(l.label, 10) + textWidth(t.label, 10)) / 2 + 14) kept.push(t); return kept; }, []) as t}<text x={pad + t.y} y={H - 8} text-anchor="middle" class="ov-label">{t.label}</text>{/each}
        {#if cam.k > 1.02}<rect x={win.x0} y={H - OV + 2} width={Math.max(6, win.x1 - win.x0)} height={OV - 8} rx="5" class="ov-win" />{/if}
      </g>
    </svg>
  </div>
  <Grip name="centuries" />
  <aside class="lens-side">
    {#if chosen?.kind === "pair"}
      {@const t = pairOf(chosen)}
      <button class="btn quiet" onclick={() => (chosen = null)}>← Back</button>
      <div class="duo">{#each [t.a, t.b] as id}<button class="face" onclick={() => { chosen = null; app.lensFocus = id; }} aria-label={label(id)}>{#if portrait(id)}<img src={portrait(id)} alt="" />{:else}{label(id)[0]}{/if}</button>{/each}</div>
      <h2>{label(t.a)} and {label(t.b)}</h2>
      <p class="sub"><span class="lens-num">{t.n}</span> passages together · <span class="lens-num">{apart(t.a, t.b)}</span> years apart</p>
      <Evidence passages={t.evidence} mark={[t.a, t.b]} />
    {:else if chosen?.kind === "said"}
      {@const s = data.said[chosen.i]}
      <button class="btn quiet" onclick={() => (chosen = null)}>← Back</button>
      <h2>{label(s.a)} <b class:against={s.kind === "against"}>{s.label}</b> {label(s.b)}</h2>
      <p class="sub">Said in the podcast · <span class="lens-num">{apart(s.a, s.b)}</span> years apart</p>
      <Evidence passages={s.evidence} mark={[s.a, s.b]} />
    {:else if person}
      {@const list = partners(data, person, weak)}
      <div class="who">
        {#if portrait(person)}<img src={portrait(person)} alt="" />{/if}
        <div><h2><button class="name" onclick={() => open(person)}>{label(person)}</button></h2><p class="sub">{life(person)}</p></div>
      </div>
      {#if mode === "together"}
        <h3>Named together with</h3>
        {#each list as { t, other } (other)}
          <button class="lens-row" onclick={() => (chosen = { kind: "pair", a: t.a, b: t.b })} onpointerenter={() => (pointed = other)} onpointerleave={() => (pointed = null)}>
            <i class="bar" style:width="{Math.round(6 + (50 * t.n) / list[0].t.n)}px"></i>{label(other)}<small>{t.n} · {apart(person, other)} yrs</small>
          </button>
        {:else}<p class="empty">Named with no one else who has known dates.</p>{/each}
        {#if leftOut}<p class="sub">{leftOut} more named once, several sentences apart, are left out; “Include weak associations” in the filters shows them.</p>{/if}
      {:else}
        <h3>Said</h3>
        {#each saids as { s, i } (i)}<button class="lens-row" onclick={() => (chosen = { kind: "said", i })}>{label(s.a)} <b class:against={s.kind === "against"}>{s.label}</b> {label(s.b)}</button>
        {:else}<p class="empty">No stated relation with a dated person.</p>{/each}
      {/if}
      <button class="btn quiet" onclick={() => (app.lensFocus = null)}>Show everyone</button>
    {:else if mode === "together"}
      <h3>Most often named together</h3>
      {#each [...pairs].sort((a, b) => b.n - a.n).slice(0, 16) as t (t.a + t.b)}
        <button class="lens-row" onclick={() => (chosen = { kind: "pair", a: t.a, b: t.b })}>{label(t.a)} · {label(t.b)}<small>{t.n}</small></button>
      {/each}
      <h3>Furthest apart</h3>
      {#each [...pairs].sort((a, b) => apart(b.a, b.b) - apart(a.a, a.b)).slice(0, 6) as t (t.a + t.b)}
        <button class="lens-row" onclick={() => (chosen = { kind: "pair", a: t.a, b: t.b })}>{label(t.a)} · {label(t.b)}<small>{apart(t.a, t.b)} yrs</small></button>
      {/each}
    {:else}
      <h3>Said between dated people</h3>
      {#each saids as { s, i } (i)}<button class="lens-row" onclick={() => (chosen = { kind: "said", i })}>{label(s.a)} <b class:against={s.kind === "against"}>{s.label}</b> {label(s.b)}</button>{/each}
    {/if}
  </aside>
</div>

<div class="lens-caption">
  <ViewControls docked zoom={{ zoomIn: () => zoomAt(pad + inner / 2, 1.6), zoomOut: () => zoomAt(pad + inner / 2, 1 / 1.6), home: fit, homeLabel: "Whole axis (0)" }} />
  {#if mode === "together"}
    <span class="key"><svg width="26" height="10" aria-hidden="true"><path d="M1 9 Q13 -5 25 9" fill="none" stroke="var(--hue-1)" stroke-width="2" /></svg>an arc's width: passages together</span>
  {:else}
    <span class="key"><svg width="26" height="10" aria-hidden="true"><path d="M1 9 Q13 -5 25 9" fill="none" stroke="var(--ink-2)" stroke-width="1.8" /></svg>builds on, comments</span>
    <span class="key"><svg width="26" height="10" aria-hidden="true"><path d="M1 9 Q13 -5 25 9" fill="none" stroke="var(--hue-2)" stroke-width="1.8" stroke-dasharray="5 4" /></svg>argues against</span>
  {/if}
  <span class="figs">
    <span><b>{data.together.length}</b> pairs named together</span>
    <span><b>{figures.far}%</b> lived more than 500 years apart</span>
    <span><b>{figures.median}</b> years apart, the median pair</span>
    <span><b>{data.said.length}</b> relations said</span>
  </span>
</div>

<style>
  .centuries { cursor: grab; touch-action: none; outline: none; }
  .centuries:focus-visible { box-shadow: 0 0 0 2px var(--accent) inset; }
  .centuries.dragging { cursor: grabbing; }
  .base { stroke: var(--ink-3); stroke-width: 1.2; }
  .tick { stroke: var(--line); stroke-dasharray: 2 5; }
  .tick-label { font-size: 11px; fill: var(--ink-3) !important; font-family: var(--font-data) !important; }
  .break { font-size: 13px; font-weight: 700; fill: var(--ink-3) !important; paint-order: stroke; stroke: var(--surface); stroke-width: 4px; }
  .life { fill: color-mix(in srgb, var(--hue-1) 35%, transparent); }
  .arc { fill: none; transition: opacity var(--quick); }
  .faint path { fill: none; stroke: var(--hue-1); stroke-width: 0.7; opacity: 0.09; pointer-events: none; }
  .face .ring { fill: var(--surface); stroke: var(--hue-1); stroke-width: 2; }
  .face.sel .ring { stroke-width: 3; }
  .face.faded { opacity: 0.3; }
  .arc.together { stroke: var(--hue-1); }
  .arc.said { stroke: var(--ink-2); stroke-width: 1.6; opacity: 0.75; }
  .arc.against { stroke: var(--hue-2); stroke-width: 1.6; stroke-dasharray: 5 4; opacity: 0.85; }
  .dim .arc:not(.lit) { opacity: 0.08 !important; }
  .dim .arc.lit { opacity: 1 !important; }
  .hit { fill: none; stroke: transparent; stroke-width: 10; cursor: pointer; pointer-events: stroke; }
  .dot-hit { fill: transparent; cursor: pointer; }
  .dot { fill: var(--surface); stroke: var(--ink-3); stroke-width: 1.2; transition: opacity var(--quick); }
  .dot.on { fill: var(--hue-1); stroke: var(--surface); stroke-width: 1.5; }
  .dot.sel { stroke: var(--ink); stroke-width: 2.5; }
  /* The person found or chosen: a ring in the accent that pulses outward twice, then stays as a halo. */
  .locate { fill: none; stroke: var(--hue-1); stroke-width: 2; transform-box: fill-box; transform-origin: center; animation: locate 0.9s var(--ease) 2; }
  @keyframes locate { from { transform: scale(2.6); opacity: 0; } 40% { opacity: 1; } to { transform: scale(1); opacity: 1; } }
  @media (prefers-reduced-motion: reduce) { .locate { animation: none; } }
  .faded { opacity: 0.2; }
  .leader { stroke: var(--line); stroke-width: 1; opacity: 0.8; }
  .name-label { font-size: 11.5px; fill: var(--ink-3) !important; cursor: pointer; paint-order: stroke; stroke: var(--surface); stroke-width: 5px; stroke-linejoin: round; }
  .name-label.on { fill: var(--ink) !important; }
  .name-label.strong { font-weight: 700; }
  .ov-bg { fill: color-mix(in srgb, var(--ink) 3%, transparent); cursor: pointer; }
  .ov-line { stroke: var(--line); }
  .ov-tick { stroke: var(--ink-3); opacity: 0.35; }
  .ov-tick.on { stroke: var(--hue-1); opacity: 0.9; }
  .ov-label { font-size: 10px; fill: var(--ink-3) !important; font-family: var(--font-data) !important; pointer-events: none; }
  .ov-win { fill: color-mix(in srgb, var(--hue-1) 12%, transparent); stroke: var(--hue-1); stroke-width: 1.5; pointer-events: none; }
  .float { position: absolute; z-index: 2; }
  .who { display: flex; gap: 12px; align-items: center; }
  .who img { width: 56px; height: 56px; border-radius: 50%; object-fit: cover; object-position: top; flex: none; }
  .duo { display: flex; margin: 6px 0 8px; }
  .face { width: 52px; height: 52px; border-radius: 50%; border: 0; padding: 0; overflow: hidden; cursor: pointer; display: grid; place-items: center; background: var(--hue-1); color: #fff; font-weight: 600; box-shadow: 0 0 0 3px var(--surface); }
  .face + .face { margin-left: -10px; }
  .face img { width: 100%; height: 100%; object-fit: cover; object-position: top; }
  .name { border: 0; background: none; padding: 0; font: inherit; color: inherit; cursor: pointer; text-align: left; text-decoration: underline; text-decoration-color: var(--line); text-underline-offset: 4px; }
  .bar { display: inline-block; height: 6px; border-radius: 3px; background: var(--hue-1); flex: none; }
  b.against { color: var(--hue-2); }
  b { font-weight: 600; }
</style>
