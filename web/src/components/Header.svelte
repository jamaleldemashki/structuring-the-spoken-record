<script lang="ts">
  import { app } from "../lib/state.svelte.ts";
  import { activeFilterCount } from "../lib/filters.ts";
  import Search from "./Search.svelte";
  import ArchiveSwitch from "./ArchiveSwitch.svelte";
  import { research, showResearch } from "../lib/research/tracker.svelte.ts";

  let { filterable }: { filterable: boolean } = $props();

  type Theme = "system" | "light" | "dark";
  let theme = $state<Theme>(readTheme());
  function readTheme(): Theme {
    try { return (localStorage.getItem("theme") as Theme) || "system"; } catch { return "system"; }
  }
  $effect(() => {
    if (theme === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("theme", theme); } catch { /* storage unavailable */ }
  });
  const filterCount = $derived(activeFilterCount(app.ds!, app.filters!));
  const nextTheme: Record<Theme, Theme> = { system: "light", light: "dark", dark: "system" };
  const themeName: Record<Theme, string> = { system: "Theme follows the system", light: "Light theme", dark: "Dark theme" };
  const icons = {
    start: "M3 11l9-8 9 8M5 9.5V21h14V9.5",
    explore: "M6 6a2 2 0 1 0 0 .01M18 8a2 2 0 1 0 0 .01M9 18a2 2 0 1 0 0 .01M7.5 7.5 16 8M6.5 8 8.5 16M16.5 9.5 10.5 16.5",
    episodes: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3M5 11a7 7 0 0 0 14 0M12 18v3",
    timeline: "M3 12h18M7 8v8M12 6v12M17 9v6",
    discover: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M15.5 8.5l-2 5-5 2 2-5z",
  };
  // Three more topics that come and go by the mark's own four: each has its place, the two topics it
  // joins, and its own slow cycle, so the mark never repeats the same way twice in a row.
  const BUDS = [
    { x: 11.5, y: 23, r: 1.3, to: [[5, 18], [16, 15]], hue: "var(--hue-2)", cycle: 9, delay: 1.5 },
    { x: 23.5, y: 15.5, r: 1.2, to: [[16, 15], [21, 6]], hue: "var(--hue-1)", cycle: 11, delay: 5 },
    { x: 15.5, y: 2.6, r: 1.1, to: [[11, 7], [21, 6]], hue: "var(--hue-3)", cycle: 13, delay: 8.5 },
  ];
  // Results have no tab: they belong to a search. Back and the search field lead there again.
  const pages = $derived(([["start", "Home"], ["explore", "Map"], ["discover", "Discover"], ["episodes", "Episodes"], ["timeline", "Timeline"]] as const)
    .filter(([id]) => id !== "timeline" || app.hasLifespans));
</script>

<!-- One header for every page: the same glass pills in the same places, so moving between the map,
     Discover, the episodes and the time line nothing in it moves. The home page is the way in: it
     has its own large search field and no pages to choose, only the name of the archive. -->
<header class:gateway={app.view === "start"}>
  <button class="brand" title="Home" onclick={() => app.goHome()}>
    <!-- Four topics and their links: the mark of the archive. Three more come and go beside them. -->
    <svg class="mark" viewBox="0 0 26 26" fill="none" aria-hidden="true">
      {#each BUDS as b}
        <g class="bud" style:--cycle="{b.cycle}s" style:--delay="{b.delay}s">
          {#each b.to as [x, y]}<line x1={x} y1={y} x2={b.x} y2={b.y} pathLength="1" stroke="var(--ink-3)" stroke-width="0.8" />{/each}
          <circle cx={b.x} cy={b.y} r={b.r} fill={b.hue} />
        </g>
      {/each}
      <path d="M5 18 11 7l5 8 5-9" stroke="var(--ink-3)" stroke-width="1" opacity=".6" />
      <circle cx="5" cy="18" r="2.6" fill="var(--hue-1)" /><circle cx="11" cy="7" r="2" fill="var(--hue-2)" /><circle cx="16" cy="15" r="2.2" fill="var(--hue-3)" /><circle cx="21" cy="6" r="1.6" fill="var(--ink)" /></svg>
    <b>{app.ds!.site.title}</b>{#if app.ds!.site.subtitle && app.view === "start"}<i class="rule" aria-hidden="true"></i><span>{app.ds!.site.subtitle}</span>{/if}
  </button>
  {#if app.view !== "start"}
    <Search />
    <nav class="tabs" aria-label="Pages">
      {#each pages as [id, label]}
        <button class:home={id === "start"} aria-current={app.view === id ? "page" : undefined} class:on={app.view === id} onclick={() => app.goTo(id)}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d={icons[id]} /></svg>{label}
        </button>
      {/each}
    </nav>
  {/if}
  <div class="right">
    {#if filterable}
      <button class="btn ghost" aria-expanded={app.ui.filtersOpen} aria-controls="filters" onclick={() => (app.ui.filtersOpen = !app.ui.filtersOpen)}>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5h18l-7 8v6l-4 2v-8z" /></svg>
        Filters{#if filterCount}<b class="badge">{filterCount}</b>{/if}
      </button>
    {/if}
    <!-- Research feedback, only where a study is configured (lib/research), and not on the way in. -->
    {#if showResearch() && app.view !== "start"}
      <button class="btn ghost feedback lit" class:at-rest={research.panel} class:calling={research.reminder.open} aria-expanded={research.panel} onclick={() => (research.panel = !research.panel)} title="Share feedback or open the evaluation">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20.5l1.4-4.9A8 8 0 1 1 21 12z" /></svg>
        Feedback{#if research.session}<i class="live" title="Study session running"></i>{/if}<span class="halo" aria-hidden="true"><span></span></span>
      </button>
    {/if}
    <button class="btn quiet icon" title="{themeName[theme]}. Click to change." aria-label={themeName[theme]} onclick={() => (theme = nextTheme[theme])}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        {#if theme === "dark"}<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" />
        {:else if theme === "light"}<circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4 12H2M22 12h-2M5.6 5.6 4.2 4.2M19.8 19.8l-1.4-1.4M18.4 5.6l1.4-1.4M4.2 19.8l1.4-1.4" />
        {:else}<circle cx="12" cy="12" r="9" /><path d="M12 3v18a9 9 0 0 0 0-18z" fill="currentColor" stroke="none" />{/if}
      </svg>
    </button>
  </div>
  <!-- The corner: the way to the other archives of this build, if it has any. -->
  <ArchiveSwitch roomy={app.view === "start"} />
</header>

<style>
  header { display: flex; align-items: center; gap: 8px 16px; padding-block: 10px 6px; min-height: 52px; }
  /* The three that come and go: their links draw out from the mark's topics, then the topic swells
     in; a while later it fades and the links withdraw. Hidden at rest, so without motion the mark
     is its four topics. */
  .bud { opacity: 0; animation: bud var(--cycle) var(--ease) var(--delay) infinite; }
  .bud line { stroke-dasharray: 1; stroke-dashoffset: 1; opacity: 0.55; animation: bud-link var(--cycle) var(--ease) var(--delay) infinite; }
  .bud circle { transform-box: fill-box; transform-origin: center; transform: scale(0); animation: bud-node var(--cycle) var(--ease) var(--delay) infinite; }
  @keyframes bud { 0%, 100% { opacity: 0; } 6%, 52% { opacity: 1; } 64% { opacity: 0; } }
  @keyframes bud-link { 0% { stroke-dashoffset: 1; } 16%, 50% { stroke-dashoffset: 0; } 62%, 100% { stroke-dashoffset: -1; } }
  @keyframes bud-node { 0%, 10% { transform: scale(0); } 22%, 48% { transform: scale(1); } 58%, 100% { transform: scale(0); } }
  .brand { display: flex; align-items: center; gap: 9px; border: 0; background: none; padding: 0; cursor: pointer; color: inherit; font: inherit; text-align: left; flex: none; }
  .brand:hover b { text-decoration: underline; text-underline-offset: 4px; text-decoration-thickness: 1px; }
  .mark { width: 26px; height: 26px; flex: none; transition: transform var(--slow) var(--spring); }
  .brand:hover .mark { transform: rotate(-8deg) scale(1.08); }
  .brand b { font-family: var(--font-read); font-size: 19px; font-weight: 600; letter-spacing: -0.01em; white-space: nowrap; }
  .brand span { font-size: 12px; color: var(--ink-3); white-space: nowrap; }
  .brand .rule { width: 1px; height: 16px; background: var(--line); flex: none; }
  .tabs { display: flex; gap: 2px; flex: none; }
  .tabs button { display: inline-flex; align-items: center; gap: 6px; border: 0; background: none; padding: 6px 11px; border-radius: 10px; transition: background-color var(--quick), color var(--quick); cursor: pointer; color: var(--ink-2); font-weight: 500; }
  .tabs button:hover { background: var(--surface-2); color: var(--ink); }
  .tabs button.on { background: var(--surface-2); color: var(--ink); }
  .tabs .home { display: none; }
  .tabs svg { display: none; }
  .right { margin-left: auto; display: flex; gap: 6px; align-items: center; flex: none; }
  .feedback .live { width: 6px; height: 6px; border-radius: 50%; background: var(--hue-3); margin-left: 2px; }
  /* The light around it is the shared .lit (app.css); it rests while the panel is open. */
  .feedback { --lit-r: var(--radius-s); }
  /* The one coloured action in the header: the evaluation's blue as a soft fill, its text deepened
     for contrast, the travelling light around it kept. Calling: while the reminder card hangs from
     it, its glow breathes, so card and button read as one. */
  .right .feedback.btn.ghost { background: var(--call-soft); color: var(--call-ink); font-weight: 600; }
  .right .feedback.btn.ghost:hover, .right .feedback.btn.ghost[aria-expanded="true"] { background: color-mix(in srgb, var(--call) 22%, var(--surface)); }
  .feedback.lit::before { background: var(--arc), linear-gradient(color-mix(in srgb, var(--call) 45%, transparent), color-mix(in srgb, var(--call) 45%, transparent)); }
  .feedback.lit.at-rest::before { background: linear-gradient(var(--call), var(--call)); }
  .feedback.calling > :global(.halo) { opacity: 1; animation: calling 1.8s var(--ease) infinite; }
  @keyframes calling { 50% { filter: blur(7px); opacity: 0.55; } }
  @media (prefers-reduced-motion: reduce) { .feedback.calling > :global(.halo) { animation: none; } }
  @media (max-width: 1100px) { .feedback { font-size: 0; gap: 0; } }
  .badge { background: var(--accent); color: var(--accent-ink); border-radius: 999px; font-size: 11px; padding: 0 6px; font-weight: 600; }
  @media (max-width: 1240px) { header:not(.gateway) .brand span, header:not(.gateway) .brand .rule { display: none; } }
  @media (max-width: 560px) { .brand span, .brand .rule { display: none; } }
  /* On every page the brand, the pages and the actions are glass pills, as over the map. */
  /* Fixed sizes, so the field and the pages stand in the same place on every page: the field does
     not take up what the map's Filters button leaves free elsewhere. */
  @media (min-width: 761px) {
    header { padding: 0; margin-block: 12px 6px; min-height: 0; height: 42px; gap: 10px; }
    header :global(.search) { flex: 0 1 420px; }
    .brand, .tabs, .right { height: 42px; padding: 0 14px 0 12px; border: 1px solid var(--line); border-radius: 14px;
      background: var(--glass); backdrop-filter: blur(14px) saturate(1.2); -webkit-backdrop-filter: blur(14px) saturate(1.2); box-shadow: var(--shadow-s); }
    .tabs, .right { padding: 0 4px; align-items: center; }
    .tabs button.on { background: color-mix(in srgb, var(--ink) 9%, transparent); }
    .tabs button:hover { background: color-mix(in srgb, var(--ink) 6%, transparent); }
    .right :global(.btn.ghost) { border-color: transparent; background: none; }
    .right :global(.btn.ghost:hover), .right :global(.btn.ghost[aria-expanded="true"]) { background: color-mix(in srgb, var(--ink) 7%, transparent); }
    .gateway .brand { padding-right: 16px; gap: 10px; }
  }
  @media (max-width: 900px) { header { flex-wrap: wrap; height: auto; } header :global(.search) { order: 5; flex-basis: 100%; max-width: none; } }
  /* On a phone the pages go to a bar at the bottom, where a thumb reaches them. */
  @media (max-width: 760px) {
    .brand b { font-size: 17px; }
    .tabs { position: fixed; z-index: 30; left: 0; right: 0; bottom: 0; height: 56px; background: var(--surface); border-top: 1px solid var(--line); padding-bottom: env(safe-area-inset-bottom, 0px); }
    .tabs button { flex: 1; flex-direction: column; justify-content: center; gap: 1px; font-size: 11px; border-radius: 0; }
    .tabs button.on { background: none; color: var(--ink); font-weight: 600; }
    .tabs .home { display: inline-flex; }
    .tabs svg { display: block; }
  }
</style>
