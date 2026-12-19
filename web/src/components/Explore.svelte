<script lang="ts">
  import { untrack } from "svelte";
  import { MediaQuery } from "svelte/reactivity";
  import { app } from "../lib/state.svelte.ts";
  import GraphView from "./GraphView.svelte";
  import Panel from "./Panel.svelte";

  // The filters open at the left, the details at the right. Below 1200 px the two together leave the
  // map a sliver, so there the details step aside while the filters are open and come back when they
  // close. Choosing something new on the map brings the details back and closes the filters.
  const tight = new MediaQuery("(min-width: 761px) and (max-width: 1199px)");
  const filtersShown = $derived(app.ui.filtersOpen && !app.ui.full);
  const panelShown = $derived(app.ui.panelOpen && app.view === "explore" && !(tight.current && filtersShown));
  $effect(() => {
    void app.selection;
    untrack(() => { if (tight.current && app.ui.filtersOpen && app.ui.panelOpen) app.ui.filtersOpen = false; });
  });
</script>

<!-- The details belong to the map in every view of it, the full view too. -->
<!-- The map stays made while other pages are open; its details are shown only while it is. -->
<div class="explore" class:nopanel={!panelShown} class:filtered={filtersShown && app.view === "explore"}>
  <GraphView />
  {#if panelShown}<Panel />{/if}
</div>

<style>
  .explore { display: grid; grid-template-columns: minmax(0, 1fr) 380px; gap: 10px; height: 100%; }
  .explore.nopanel { grid-template-columns: minmax(0, 1fr); }
  /* On a narrow window the details lie over the graph, which keeps the whole width. */
  @media (max-width: 980px) { .explore { grid-template-columns: minmax(0, 1fr); } }
  /* Over the full-window map the details float at the right, as glass. The map's controls keep clear
     of both panels: --panel-room at the right, --filter-room at the left. */
  @media (min-width: 761px) {
    :global(.immersive) .explore { display: block; position: relative; --panel-room: 0px; --filter-room: 0px; }
    :global(.immersive) .explore:not(.nopanel) { --panel-room: 392px; }
    :global(.immersive) .explore.filtered { --filter-room: 352px; }
    :global(.immersive) .explore :global(.panel) { position: absolute; z-index: 15; top: var(--chrome-top); right: 12px; bottom: 12px; width: 380px;
      background: var(--glass); backdrop-filter: blur(16px) saturate(1.2); -webkit-backdrop-filter: blur(16px) saturate(1.2);
      border-radius: 18px; box-shadow: var(--shadow); }
    :global(.immersive) .explore :global(.panel .close) { background: none; }
  }
</style>
