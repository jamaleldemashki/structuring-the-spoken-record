<script lang="ts">
  // The way to the other archives this build serves (data/archives.json). Opening one loads the app
  // again on that archive's data, at its home page. With one archive there is nothing to show.
  import { onMount } from "svelte";
  import { archiveHref, archivePath, loadArchives, otherArchives, type Archive } from "../lib/archives.ts";

  // Roomy: the home page, where the header has space for the name of the other archive.
  let { roomy = false }: { roomy?: boolean } = $props();

  let list = $state<Archive[]>([]);
  onMount(() => { void loadArchives().then((found) => (list = found)); });
  const current = archivePath(location.search);
  const others = $derived(otherArchives(list, current));
  // Each archive keeps its colour by its place in the list, so the two cards trade colours when
  // the switch is used from the other side.
  const HUES = ["var(--hue-1)", "var(--hue-2)", "var(--hue-3)"];
  const hueOf = (a: Archive | undefined) => HUES[Math.max(0, a ? list.indexOf(a) : 0) % HUES.length];
  const here = $derived(list.find((a) => a.path === current));
</script>

{#each others as a (a.path)}
  <a class="switch" class:roomy href={archiveHref(a, location.search)} style:--to={hueOf(a)} style:--from={hueOf(here)}
     aria-label={`Switch to the archive ${a.title}`}>
    <!-- Two archives as two cards: the open one behind, the other in front. They trade places on hover. -->
    <svg class="cards" viewBox="0 0 30 26" aria-hidden="true">
      <g class="back"><rect x="2" y="7" width="16" height="16" rx="4" /></g>
      <g class="front"><rect x="11" y="3" width="16" height="16" rx="4" /><path d="M15 8.5h8M15 11.5h6M15 14.5h7" /></g>
    </svg>
    <span class="words"><small>Switch archive</small><b>{a.title}</b></span>
    <span class="card" aria-hidden="true">
      <b>{a.title}</b>
      {#if a.subtitle}<span>{a.subtitle}</span>{/if}
      {#if a.episodes}<i>{a.episodes.toLocaleString("en")} episodes · opens on its home page</i>{:else}<i>Opens on its home page</i>{/if}
    </span>
  </a>
{/each}

<style>
  .switch { position: relative; display: inline-flex; align-items: center; gap: 9px; flex: none; height: 42px; box-sizing: border-box;
    padding: 0 14px 0 9px; border: 1px solid var(--line); border-radius: var(--radius); color: var(--ink); text-decoration: none;
    background: var(--glass); backdrop-filter: blur(14px) saturate(1.2); -webkit-backdrop-filter: blur(14px) saturate(1.2); box-shadow: var(--shadow-s);
    transition: transform var(--quick) var(--spring), border-color var(--quick), box-shadow var(--base) var(--ease); }
  .switch:hover, .switch:focus-visible { border-color: color-mix(in srgb, var(--to) 50%, var(--line));
    box-shadow: var(--shadow-s), 0 0 0 4px color-mix(in srgb, var(--to) 12%, transparent); transform: translateY(-1px); }
  .switch:active { transform: scale(0.97); }
  .switch:focus-visible { outline: 2px solid var(--to); outline-offset: 2px; }

  .cards { width: 30px; height: 26px; flex: none; overflow: visible; }
  .cards g { transition: transform var(--base) var(--spring); }
  .back rect { fill: color-mix(in srgb, var(--from) 12%, var(--surface)); stroke: color-mix(in srgb, var(--from) 60%, var(--line)); stroke-width: 1.2; }
  .front rect { fill: color-mix(in srgb, var(--to) 18%, var(--surface)); stroke: var(--to); stroke-width: 1.5; }
  .front path { fill: none; stroke: var(--to); stroke-width: 1.4; stroke-linecap: round; opacity: 0.85; }
  .switch:hover .front, .switch:focus-visible .front { transform: translate(-4px, 3px); }
  .switch:hover .back, .switch:focus-visible .back { transform: translate(4px, -3px); }

  .words { display: grid; line-height: 1.12; text-align: left; }
  .words small { font-size: 9.5px; font-weight: 600; letter-spacing: 0.09em; text-transform: uppercase; color: var(--ink-3); }
  .words b { font-family: var(--font-read); font-size: 14.5px; font-weight: 600; letter-spacing: -0.005em; white-space: nowrap; }

  /* What the other archive is, under the switch while the pointer or the focus is on it. */
  .card { position: absolute; z-index: 40; top: calc(100% + 8px); right: 0; width: max-content; max-width: 400px; display: grid; gap: 3px;
    padding: 10px 13px 11px; border: 1px solid var(--line); border-radius: var(--radius-s); background: var(--surface); box-shadow: var(--shadow);
    font-size: 12.5px; line-height: 1.4; color: var(--ink-2); text-align: left; white-space: normal;
    opacity: 0; transform: translateY(-4px); pointer-events: none; transition: opacity var(--quick) var(--ease), transform var(--quick) var(--ease); }
  .card::before { content: ""; position: absolute; left: 13px; right: 13px; top: 0; height: 2px; border-radius: 0 0 2px 2px; background: var(--to); }
  .card b { font-family: var(--font-read); font-size: 15px; color: var(--ink); }
  .card i { font-style: normal; font-size: 11.5px; color: var(--ink-3); }
  .switch:hover .card, .switch:focus-visible .card { opacity: 1; transform: none; transition-delay: 250ms; }

  @media (prefers-reduced-motion: reduce) {
    .switch, .cards g, .card { transition: none; }
    .switch:hover, .switch:focus-visible { transform: none; }
  }
  /* Beside the search field and the pages there is room for the cards only, unless the screen is wide. */
  @media (max-width: 1480px) { .switch:not(.roomy) { padding: 0 6px; width: 42px; justify-content: center; } .switch:not(.roomy) .words { display: none; } }
  @media (max-width: 760px) {
    .switch { height: 36px; width: 40px; padding: 0; justify-content: center; box-shadow: none; }
    .words, .card { display: none; }
  }
</style>
