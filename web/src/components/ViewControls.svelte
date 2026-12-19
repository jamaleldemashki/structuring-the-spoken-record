<script lang="ts">
  // How a picture is viewed, the same on every page that has one: zoom (if the picture zooms), what is
  // particular to the page (the map's 2D and 3D), and full screen, always at the bottom left.
  //
  // Two placements, by the kind of picture:
  // - floating (default): a glass column in the corner of a free canvas (the map, the Atlas), which
  //   the person can pan out from under it. The containing element must be positioned.
  // - docked: a row at the start of the caption line under a picture with a fixed layout (axes,
  //   labels, columns: Across centuries, Genealogy, Fingerprints, Concepts in time). Anything floating
  //   there would cover data that cannot be moved away, so the controls take a place of their own.
  import type { Snippet } from "svelte";
  import { app } from "../lib/state.svelte.ts";

  type Zoom = { zoomIn: () => void; zoomOut: () => void; home: () => void; homeLabel: string };
  // raised: the picture has a strip along its bottom (the map's line of episodes, the overview of the
  // centuries); the column stands on it rather than over it. lift: that strip's height in px.
  let { zoom, children, raised = false, lift = 34, docked = false }: { zoom?: Zoom; children?: Snippet; raised?: boolean; lift?: number; docked?: boolean } = $props();

  /** Full screen: the page hides the site's header and gives the picture the window, and the browser
   *  its whole screen where it allows it. Esc leaves both. */
  function full() {
    app.ui.full = !app.ui.full;
    if (app.ui.full && !document.fullscreenElement) document.documentElement.requestFullscreen?.().catch(() => {});
    if (!app.ui.full && document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
  }
</script>

<svelte:document onfullscreenchange={() => { if (!document.fullscreenElement && app.ui.full) app.ui.full = false; }} />

<div class="view-controls" class:docked style:bottom={raised && !docked ? `${12 + lift}px` : undefined} role="group" aria-label="View">
  {#if zoom}
    <button aria-label="Zoom in" title="Zoom in" onclick={zoom.zoomIn}>+</button>
    <button aria-label="Zoom out" title="Zoom out" onclick={zoom.zoomOut}>−</button>
    <button aria-label={zoom.homeLabel} title={zoom.homeLabel} onclick={zoom.home}>⌂</button>
    <i class="sep"></i>
  {/if}
  {#if children}{@render children()}<i class="sep"></i>{/if}
  <button aria-pressed={app.ui.full} aria-label={app.ui.full ? "Leave full screen" : "Full screen"} title={app.ui.full ? "Leave full screen (Esc)" : "Full screen"} onclick={full}>
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d={app.ui.full ? "M9 3v6H3M15 3v6h6M9 21v-6H3M15 21v-6h6" : "M3 9V3h6M21 9V3h-6M3 15v6h6M21 15v6h-6"} /></svg>
  </button>
</div>

<style>
  /* --filter-room: the width the Filters panel takes at the left of the map (Explore.svelte); the
     column moves aside with the map's toolbar, so the panel never covers it. 0 everywhere else. */
  .view-controls { position: absolute; z-index: 5; left: calc(12px + var(--filter-room, 0px)); bottom: 12px; display: flex; flex-direction: column; align-items: center; gap: 2px;
    padding: 3px; border: 1px solid var(--line); border-radius: 14px; background: var(--glass);
    backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px); box-shadow: var(--shadow-s); transition: bottom var(--slow) var(--ease), left var(--slow) var(--ease); }
  .view-controls :global(button) { border: 0; background: none; width: 32px; height: 30px; border-radius: 10px; cursor: pointer; font: inherit; font-size: 16px; color: var(--ink); display: grid; place-items: center; }
  .view-controls :global(button:hover) { background: color-mix(in srgb, var(--ink) 7%, transparent); }
  .view-controls :global(button.dim) { font-size: 11.5px; font-weight: 600; color: var(--ink-2); }
  .view-controls :global(button[aria-pressed="true"]) { background: color-mix(in srgb, var(--ink) 10%, transparent); color: var(--ink); }
  .view-controls :global(button:disabled) { opacity: 0.4; cursor: not-allowed; }
  .view-controls :global(button:focus-visible) { outline: 2px solid var(--accent); outline-offset: -2px; }
  @media (pointer: coarse) { .view-controls :global(button) { width: 40px; height: 40px; } }
  .sep { width: 18px; height: 1px; margin: 2px 0; background: var(--line); }
  /* Docked: the same group as a row, in the flow of the caption line, sized to it. */
  .view-controls.docked { position: static; flex-direction: row; flex: none; padding: 2px; border-radius: 11px; box-shadow: none; background: var(--surface); }
  .view-controls.docked :global(button) { width: 30px; height: 26px; border-radius: 9px; font-size: 15px; }
  .view-controls.docked .sep { width: 1px; height: 14px; margin: 0 2px; }
  @media (pointer: coarse) { .view-controls.docked :global(button) { width: 38px; height: 36px; } }
</style>
