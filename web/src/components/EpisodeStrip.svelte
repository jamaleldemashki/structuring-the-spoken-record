<script lang="ts">
  // The passages of a topic per episode, one bar per episode of the archive in order of publication
  // (lib/episodeStrip.ts holds the arithmetic). With hundreds of episodes a bar is thinner than a
  // pixel, so the strip zooms:
  //   pinch, or Ctrl/Cmd + scroll, zooms at the pointer; a horizontal scroll or a drag moves the
  //   window; double click zooms in; the buttons zoom around the middle and show the whole archive;
  //   the overview under a zoomed strip shows where the window is and can be dragged.
  // The pointer is drawn to the nearest episode with passages, and the line under the strip names
  // it (code, title, date, passages). Zoomed in far enough, each bar carries its episode number.
  // Plain vertical scrolling is left to the panel, so the strip never traps the page.
  // Keys: arrows step between the episodes with passages, Enter shows only that episode, + and -
  // zoom, 0 shows the whole archive.
  import { formatDay, plural } from "../lib/format.ts";
  import { reducedMotion } from "../lib/motion.ts";
  import type { Episode } from "../lib/types.ts";
  import { aimAt, clampView, episodeNumber, indexAt, panBy, reveal, stepMentioned, yearTicks, zoomAt, type StripView } from "../lib/episodeStrip.ts";

  let { episodes, counts, selected, onselect }: { episodes: Episode[]; counts: Map<string, number>; selected: string | null; onselect: (id: string | null) => void } = $props();

  const n = $derived(episodes.length);
  const per = $derived(episodes.map((ep) => counts.get(ep.id) ?? 0));
  const most = $derived(Math.max(1, ...per));
  const dates = $derived(episodes.map((ep) => ep.date ?? null));
  const H = 44, NUM = 14, YEARS = 14, OV = 10;

  let W = $state(360);
  // The window shown (cam) glides to the window asked for (target).
  let cam = $state<StripView>({ lo: 0, span: 1 });
  // Reactive too: what is zoomed, and which buttons work, follow the window asked for.
  let target = $state.raw<StripView>({ lo: 0, span: 1 });
  let frame = 0;
  $effect.pre(() => { const whole = { lo: 0, span: n }; cam = whole; target = whole; });
  $effect(() => () => cancelAnimationFrame(frame));
  function go(next: StripView) {
    target = clampView(next, n);
    if (reducedMotion()) { cam = target; return; }
    if (frame) return;
    let then = performance.now();
    const step = (t: number) => {
      const e = 1 - Math.exp(-Math.min(0.1, (t - then) / 1000) * 18); then = t;
      const span = cam.span * Math.exp(Math.log(target.span / cam.span) * e), lo = cam.lo + (target.lo - cam.lo) * e;
      // Done once the rest is under a few hundredths of a bar, measured in pixels, so the tail of the
      // curve does not linger.
      const done = Math.abs(W / span - W / target.span) * target.span < 0.5 && Math.abs(lo - target.lo) * (W / target.span) < 0.3;
      cam = done ? target : { lo, span };
      frame = done ? 0 : requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
  }
  const zoomed = $derived(target.span < n - 0.01 || cam.span < n - 0.01);
  const fit = () => go({ lo: 0, span: n });
  const zoomBy = (f: number, at = 0.5) => go(zoomAt(target, n, f, at));

  // Geometry of what is in view.
  const px = $derived(W / cam.span);
  const gap = $derived(px >= 4 ? 1 : px >= 2 ? 0.5 : 0);
  const first = $derived(Math.max(0, Math.floor(cam.lo)));
  const last = $derived(Math.min(n - 1, Math.ceil(cam.lo + cam.span)));
  const xOf = (i: number) => (i - cam.lo) * px;
  const numbers = $derived(px >= 22);
  const ticks = $derived(numbers ? [] : yearTicks(dates, cam, W, 34));

  // Pointing: the nearest episode with passages; and the cursor of the keys.
  let aimed = $state<number | null>(null);
  let cursor = $state<number | null>(null);
  const shown = $derived(aimed ?? cursor ?? (selected ? episodes.findIndex((ep) => ep.id === selected) : null));
  const reach = $derived(Math.max(8, px / 2));
  let strip = $state<SVGSVGElement | null>(null);
  const localX = (e: { clientX: number }) => e.clientX - (strip?.getBoundingClientRect().left ?? 0);

  // Gestures. Two pointers pinch, one drags when zoomed; a press that hardly moves is a click.
  const pointers = new Map<number, number>();
  let drag: { x: number; lo: number; moved: number } | null = null;
  let pinch: { d: number; span: number; mid: number; lo: number } | null = null;
  let dragging = $state(false);
  function down(e: PointerEvent) {
    strip?.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, localX(e));
    if (pointers.size === 2) { const [a, b] = [...pointers.values()]; pinch = { d: Math.abs(a - b) || 1, span: target.span, mid: (a + b) / 2, lo: target.lo }; drag = null; }
    else drag = { x: e.clientX, lo: target.lo, moved: 0 };
  }
  function move(e: PointerEvent) {
    const x = localX(e);
    if (pointers.has(e.pointerId)) pointers.set(e.pointerId, x);
    if (pinch && pointers.size === 2) {
      const [a, b] = [...pointers.values()], f = (Math.abs(a - b) || 1) / pinch.d;
      const at = pinch.mid / W, pivot = pinch.lo + at * pinch.span;
      cancelAnimationFrame(frame); frame = 0;
      cam = target = clampView({ lo: pivot - at * (pinch.span / f), span: pinch.span / f }, n);
      return;
    }
    if (drag) {
      drag.moved = Math.max(drag.moved, Math.abs(e.clientX - drag.x));
      if (drag.moved > 3 && zoomed) {
        dragging = true; cancelAnimationFrame(frame); frame = 0;
        cam = target = clampView({ lo: drag.lo - (e.clientX - drag.x) / px, span: target.span }, n);
        aimed = null; return;
      }
    }
    aimed = aimAt(cam, W, x, per, reach);
  }
  function up(e: PointerEvent) {
    if (!pointers.has(e.pointerId)) return;
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    const click = drag && drag.moved <= 3;
    drag = null; dragging = false;
    if (!click) return;
    const i = aimAt(cam, W, localX(e), per, reach);
    if (i !== null) { cursor = i; onselect(selected === episodes[i].id ? null : episodes[i].id); }
  }
  function wheel(e: WheelEvent) {
    const sideways = Math.abs(e.deltaX) > Math.abs(e.deltaY);
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      // A pinch sends many small steps, a mouse wheel few large ones: each step is capped, so one
      // notch zooms by at most about 1.4 and a pinch stays smooth.
      const d = Math.max(-35, Math.min(35, e.deltaY * (e.deltaMode === 1 ? 16 : 1)));
      zoomBy(Math.exp(-d * 0.01), localX(e) / W);
    } else if ((sideways || e.shiftKey) && zoomed) {
      e.preventDefault();
      const d = sideways ? e.deltaX : e.deltaY;
      cancelAnimationFrame(frame); frame = 0;
      cam = target = panBy(target, n, d / px);
    }
  }
  function key(e: KeyboardEvent) {
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      const i = stepMentioned(per, cursor ?? (selected ? episodes.findIndex((ep) => ep.id === selected) : null), e.key === "ArrowRight" ? 1 : -1);
      if (i !== null) { cursor = i; go(reveal(target, n, i)); }
    } else if ((e.key === "Enter" || e.key === " ") && cursor !== null) onselect(selected === episodes[cursor].id ? null : episodes[cursor].id);
    else if (e.key === "+" || e.key === "=") zoomBy(2, cursor !== null ? Math.min(1, Math.max(0, (cursor + 0.5 - target.lo) / target.span)) : 0.5);
    else if (e.key === "-") zoomBy(0.5);
    else if (e.key === "0") fit();
    else return;
    e.preventDefault();
  }

  // The overview under a zoomed strip: the whole archive, the window as a box that can be dragged.
  let ovDrag = false;
  function ovAt(e: PointerEvent) {
    const x = e.clientX - (e.currentTarget as Element).getBoundingClientRect().left;
    go({ lo: (x / W) * n - target.span / 2, span: target.span });
  }

  const ep = $derived(shown !== null && shown >= 0 ? episodes[shown] : null);
</script>

<div class="es">
  <!-- The strip takes the keys its label names, so it is focusable. -->
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <svg bind:this={strip} class="bars" class:zoomed class:dragging width="100%" height={H + (numbers ? NUM : YEARS)} bind:clientWidth={W} tabindex="0" role="application"
    aria-label="Passages per episode, in order of publication. Arrows step between episodes with passages, Enter shows only that episode, plus and minus zoom, 0 shows all."
    onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={up} onpointerleave={() => (aimed = null)} onwheel={wheel}
    ondblclick={(e) => zoomBy(2.5, localX(e) / W)} onkeydown={key}>
    {#if ep && shown !== null}<rect class="col" x={xOf(shown)} y="0" width={Math.max(px, 3)} height={H} transform="translate({px < 3 ? (px - 3) / 2 : 0} 0)" rx="2" />{/if}
    {#each { length: last - first + 1 } as _, k (first + k)}
      {@const i = first + k}
      {@const c = per[i]}
      {@const h = c ? 5 + (c / most) * (H - 7) : 2}
      <rect class="bar" class:none={!c} class:on={episodes[i].id === selected} class:aim={i === shown} x={xOf(i) + gap / 2} y={H - h} width={Math.max(0.6, px - gap)} height={h} rx={px > 5 ? 1.5 : 0} />
      {#if numbers}<text class="num" class:has={!!c} x={xOf(i) + px / 2} y={H + 11} text-anchor="middle">{episodeNumber(episodes[i].code, i)}</text>{/if}
    {/each}
    {#each ticks as t}<line class="tick" x1={t.x} x2={t.x} y1={H} y2={H + 4} /><text class="year" x={t.x + 2} y={H + 12}>{t.label}</text>{/each}
  </svg>
  {#if zoomed}
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <svg class="ov" width="100%" height={OV} aria-hidden="true"
      onpointerdown={(e) => { ovDrag = true; (e.currentTarget as Element).setPointerCapture(e.pointerId); ovAt(e); }} onpointermove={(e) => ovDrag && ovAt(e)} onpointerup={() => (ovDrag = false)}>
      <rect class="track" x="0" y={OV / 2 - 1} width={W} height="2" rx="1" />
      {#each per as c, i}{#if c}<rect class="mark" x={(i / n) * W} y="2" width="1.2" height={OV - 4} />{/if}{/each}
      <rect class="win" x={(cam.lo / n) * W} y="0.5" width={Math.max(6, (cam.span / n) * W)} height={OV - 1} rx="3" />
    </svg>
  {/if}
  <!-- What is pointed at, on two lines of fixed height: its code, date and passages beside the zoom,
       its title in full width below. With nothing pointed at, what is in view and how to move. -->
  <div class="foot" aria-live="polite">
    <p class="meta">
      {#if ep}
        <span class="code">{ep.code}</span>{#if ep.date}<span class="code">{formatDay(ep.date)}</span>{/if}<b>{plural(per[shown!], "passage")}</b>
      {:else}
        <span class="code">{zoomed ? `Episodes ${episodeNumber(episodes[first]?.code, first)} to ${episodeNumber(episodes[last]?.code, last)}` : `All ${n} episodes`}</span>
      {/if}
    </p>
    <span class="zoom" role="group" aria-label="Zoom the episodes">
      <button onclick={() => zoomBy(0.5)} disabled={!zoomed} aria-label="Zoom out" title="Zoom out (-)">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M5 12h14" /></svg></button>
      <button onclick={() => zoomBy(2)} disabled={cam.span <= Math.min(8, n) + 0.01} aria-label="Zoom in" title="Zoom in (+)">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M5 12h14M12 5v14" /></svg></button>
      <button onclick={fit} disabled={!zoomed} aria-label="Show all episodes" title="All episodes (0)">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" /></svg></button>
    </span>
    <p class="title">
      {#if ep}{ep.title}
      {:else if zoomed}<span class="hint">Drag or scroll sideways to move, 0 for all</span>
      {:else}<span class="hint">Point at a bar to see its episode; pinch or Ctrl + scroll to zoom</span>{/if}
    </p>
  </div>
</div>

<style>
  .es { display: grid; gap: 3px; min-width: 0; }
  .bars { display: block; overflow: hidden; cursor: crosshair; touch-action: pan-y; outline: none; border-radius: 6px; user-select: none; -webkit-user-select: none; }
  .bars.zoomed { cursor: grab; }
  .bars.dragging { cursor: grabbing; }
  .bars:focus-visible { box-shadow: 0 0 0 2px var(--accent); }
  .bar { fill: var(--hue-1); transition: fill var(--quick); }
  .bar.none { fill: var(--line); }
  .bar.aim:not(.none) { fill: var(--ink); }
  .bar.on { fill: var(--ink); }
  .col { fill: color-mix(in srgb, var(--ink) 8%, transparent); pointer-events: none; }
  .num { font-family: var(--font-data); font-size: 9.5px; fill: var(--ink-3); }
  .num.has { fill: var(--ink-2); font-weight: 600; }
  .tick { stroke: var(--line); }
  .year { font-family: var(--font-data); font-size: 10px; fill: var(--ink-3); }
  .ov { display: block; cursor: pointer; touch-action: none; }
  .ov .track { fill: var(--line); }
  .ov .mark { fill: color-mix(in srgb, var(--hue-1) 70%, transparent); }
  .ov .win { fill: color-mix(in srgb, var(--accent) 12%, transparent); stroke: var(--accent); stroke-width: 1; }
  .foot { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 1px 8px; min-width: 0; }
  .meta { margin: 0; display: flex; align-items: baseline; gap: 9px; min-width: 0; white-space: nowrap; overflow: hidden; }
  .meta .code { font-family: var(--font-data); font-size: 11px; color: var(--ink-3); }
  .meta b { font-size: 12.5px; font-weight: 600; color: var(--ink-2); }
  .title { grid-column: 1 / -1; margin: 0; height: 19px; font-size: 13px; font-weight: 500; color: var(--ink); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .title .hint { font-size: 12.5px; font-weight: 400; color: var(--ink-3); }
  .zoom { display: flex; gap: 2px; flex: none; padding: 2px; border-radius: 9px; background: color-mix(in srgb, var(--ink) 5%, transparent); }
  .zoom button { display: grid; place-items: center; width: 24px; height: 22px; border: 0; border-radius: 7px; background: none; color: var(--ink-2); cursor: pointer; }
  .zoom button:hover:not(:disabled) { background: var(--surface); color: var(--ink); box-shadow: var(--shadow-s); }
  .zoom button:disabled { opacity: 0.35; cursor: default; }
</style>
