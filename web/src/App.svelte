<script lang="ts">
  import { onMount, untrack } from "svelte";
  import { app } from "./lib/state.svelte.ts";
  import Header from "./components/Header.svelte";
  import FilterPanel from "./components/FilterPanel.svelte";
  import ActiveFilters from "./components/ActiveFilters.svelte";
  import Feedback from "./components/Feedback.svelte";
  import FeedbackReminder from "./components/FeedbackReminder.svelte";
  import { initResearch } from "./lib/research/tracker.svelte.ts";
  import Explore from "./components/Explore.svelte";
  import Timeline from "./components/Timeline.svelte";
  import Episodes from "./components/Episodes.svelte";
  import Start from "./components/Start.svelte";
  import Results from "./components/Results.svelte";
  import AudioBar from "./components/AudioBar.svelte";
  import Panel from "./components/Panel.svelte";
  import Discover from "./components/discover/Discover.svelte";
  import Constellation from "./components/Constellation.svelte";
  import Genesis from "./components/Genesis.svelte";
  import { ease, lift, reducedMotion, rise } from "./lib/motion.ts";
  import { entry, PASSAGE, sky } from "./lib/sky.svelte.ts";
  import { GENESIS } from "./lib/genesis.ts";
  import type { TransitionConfig } from "svelte/transition";

  let error = $state<string | null>(null);
  // Filters only change something on these pages.
  const filterable = $derived(app.view === "explore" || app.view === "results" || app.view === "timeline");
  // The map has its own place for the details.
  // Full view belongs to the map and hides only the header of the site. On other pages the header is needed.
  const bare = $derived(app.ui.full && (app.view === "explore" || app.view === "discover"));
  const floatingPanel = $derived(app.ui.panelOpen && app.view !== "explore" && app.view !== "start");

  // The map is made once and then kept, hidden, while other pages are open, as the first prototype
  // kept its sky: coming back finds it as it was left, with its layout, camera and selection, and
  // nothing is built again. It is first made when the map is opened, or earlier, when the browser
  // has nothing else to do, so the first visit is quick as well.
  let mapMade = $state(false);
  const onMap = $derived(app.view === "explore");
  // Made only now, on the way from the home page, it has no hidden state to fade in from; it fades
  // in by itself instead, so its first, unsettled picture is never shown over the leaving page.
  let bornOnTurn = $state(-1);
  $effect(() => { if (onMap && !mapMade) { bornOnTurn = app.pageTurns; mapMade = true; } });
  // Making it takes about 100 ms in one piece, which would stop the sky on the home page for a
  // moment, so it waits for a second in which nobody types or moves the pointer.
  function prepareMap() {
    let last = performance.now(), timer = 0;
    const busy = () => (last = performance.now());
    const events = ["pointermove", "keydown", "wheel", "touchstart"] as const;
    events.forEach((e) => window.addEventListener(e, busy, { passive: true }));
    const done = () => { clearTimeout(timer); events.forEach((e) => window.removeEventListener(e, busy)); };
    const idle = window.requestIdleCallback ?? ((f: () => void) => window.setTimeout(f, 50));
    const check = () => {
      if (mapMade) return done();
      if (performance.now() - last < 1000) { timer = window.setTimeout(check, 400); return; }
      idle(() => { if (performance.now() - last < 1000) { timer = window.setTimeout(check, 400); return; } mapMade = true; done(); }, { timeout: 1000 });
    };
    timer = window.setTimeout(check, 1500);
  }
  // On a phone the map lies below the header, which wraps; its top is measured while the map is
  // shown, and kept while it is hidden, so the hidden map never changes size.
  let main = $state<HTMLElement>();
  let mapTop = $state(0);
  $effect(() => {
    if (!main || !onMap) return;
    const measure = () => (mapTop = main!.getBoundingClientRect().top + 8);
    const watch = new ResizeObserver(measure);
    watch.observe(main); measure();
    return () => watch.disconnect();
  });

  // The passage between the home page and the map, as in the first prototype: the home page lifts
  // away line by line while the topics of its sky glide to their places on the map, and the map
  // comes in over them; on the way back the map fades while they glide home. The sky is drawn
  // only on the home page and during these passages.
  // Known in the same update as the new page (from app.cameFrom), so the map's own fade-in waits
  // from its first frame; it ends when its time is up, until the page changes again.
  const passageWay = $derived(reducedMotion() ? null
    : app.cameFrom === "start" && app.view === "explore" ? "toMap" as const
    : app.cameFrom === "explore" && app.view === "start" ? "fromMap" as const : null);
  let passageOver = $state(-1);
  const passage = $derived(passageWay && passageOver !== app.pageTurns ? passageWay : null);
  // Taken from the home page (enterMap: the entrance, a card, a topic, a question, a name picked in
  // the search field), the way to the map is the longer passage in which words turn into the map
  // (Genesis.svelte). The map waits, hidden, until that scene hands over to it, and the scene says
  // when it is over. Other ways to the map (the browser's back and forward) take the short glide.
  const genesis = $derived(passage === "toMap" && sky.genesis);
  let revealed = $state(false);
  $effect(() => { if (genesis) revealed = false; });
  // Once the passage is over, or was never played (reduced motion), the way in is open again.
  $effect(() => { if (app.view !== "start" && !genesis) sky.genesis = false; });
  $effect(() => {
    const way = passageWay, turn = app.pageTurns, long = untrack(() => sky.genesis);
    if (!way) return;
    // A safety net only: the scene ends itself (ondone) well before.
    const timer = window.setTimeout(() => { passageOver = turn; sky.genesis = false; }, way === "toMap" ? (long ? GENESIS.time.reveal + GENESIS.time.waitForPlaces + 2000 : PASSAGE.lead + PASSAGE.mapIn + 700) : PASSAGE.glide + PASSAGE.spread + 100);
    return () => clearTimeout(timer);
  });
  function genesisDone() { passageOver = app.pageTurns; sky.genesis = false; }
  const skyShown = $derived(app.view === "start" || passage === "toMap");

  // How a page leaves. The home page, on its way to the map, fades line by line (its .rise blocks,
  // app.css .departing) while it comes a little towards the viewer from the way in that was taken,
  // as if passed on the way into the sky behind it. The map's layout takes the header out of the
  // flow, which would move the leaving page up; so it is held where it was, measured just before.
  let pageBox: DOMRect | null = null;
  $effect.pre(() => { void app.view; pageBox = main?.querySelector(":scope > .page")?.getBoundingClientRect() ?? null; });
  function leave(node: Element): TransitionConfig {
    if (app.view === "explore" && node.querySelector(":scope > .start") && !reducedMotion()) {
      const page = node as HTMLElement, box = pageBox;
      if (box) Object.assign(page.style, { position: "fixed", left: `${box.left}px`, top: `${box.top}px`, width: `${box.width}px`, height: `${box.height}px` });
      // From where the way in was taken (enterMap), or the entrance.
      const door = entry.from ?? page.querySelector(".door")?.getBoundingClientRect(), from = box ?? page.getBoundingClientRect();
      page.style.transformOrigin = door ? `${door.left + door.width / 2 - from.left}px ${door.top + door.height / 2 - from.top}px` : "50% 30%";
      page.classList.add("departing");
      // The movement starts at once (an easing that leaves quickly), so the press is answered in the first frame.
      return { duration: 560, easing: ease, css: (t, u) => `opacity: ${Math.min(1, t * 6)}; transform: scale(${1 + 0.06 * u})` };
    }
    return lift(node);
  }

  // Where each page was scrolled to, so coming back finds the same place. Results keeps its own
  // memory, and Episodes scrolls to the passage it is asked for.
  const scrolls = new Map<string, number>();
  function keepScroll(node: HTMLElement, view: string) {
    const remembered = view === "start" || view === "timeline";
    if (remembered && scrolls.get(view)) requestAnimationFrame(() => (node.scrollTop = scrolls.get(view)!));
    const keep = () => scrolls.set(view, node.scrollTop);
    node.addEventListener("scroll", keep, { passive: true });
    return { destroy: () => node.removeEventListener("scroll", keep) };
  }

  onMount(() => {
    app.load().then(() => { document.title = app.ds!.site.title; prepareMap(); void initResearch(); }).catch((e: Error) => (error = e.message));
  });

  // Esc closes the nearest thing first. Not while typing.
  function onKey(ev: KeyboardEvent) {
    if (ev.key !== "Escape" || (ev.target as HTMLElement).closest?.("input:not([type=range]), select, textarea")) return;
    if (app.ui.connectOpen) app.ui.connectOpen = false;
    else if (app.ui.filtersOpen) app.ui.filtersOpen = false;
    else if (app.ui.panelOpen) app.closePanel();
    else if (app.ui.full) app.ui.full = false;
  }
</script>

<svelte:window onkeydown={onKey} />

{#if error}
  <div class="state"><h1>The archive could not be loaded</h1><p>{error}</p></div>
{:else if !app.ds}
  <div class="state"><p>Loading the archive…</p></div>
{:else}
  <!-- On the map the graph takes the whole window and the controls float over it. -->
  {#if skyShown}<Constellation passage={genesis ? null : passage} away={genesis} />{/if}
  {#if genesis}<Genesis onreveal={() => (revealed = true)} ondone={genesisDone} />{/if}
  {#if mapMade}
    <!-- One class attribute, so being shown and how it arrives change in the same style pass. -->
    <div class={["maplayer immersive", { bare, away: !onMap, arriving: passage === "toMap" && !genesis, born: passage === "toMap" && !genesis && bornOnTurn === app.pageTurns, held: genesis && !revealed, unveiled: genesis && revealed, parting: passage === "fromMap" }]} inert={!onMap} aria-hidden={!onMap} style:--map-top="{mapTop}px">
      <Explore />
    </div>
  {/if}
  <div class="shell" class:held={genesis && !revealed} class:audio={app.ui.audioOpen} class:wide={app.view === "explore" || app.view === "timeline" || app.view === "discover"} class:immersive={onMap} class:onmap={onMap} class:bare>
    {#if !bare}
      <Header {filterable} />
      <!-- On the map the active filters are a pill in the map's own row of controls (GraphView).
           Not on Discover: its views do not use the filters (they compare with the whole archive). -->
      {#if app.view !== "start" && app.view !== "discover" && !onMap}<ActiveFilters />{/if}
    {/if}
    <!-- Pages share one place: the one leaving lifts away while the next rises into it, so the
         change of page is one movement and never an empty screen. Each page scrolls by itself, so
         neither jumps when the other goes. -->
    <main bind:this={main}>
      {#key app.view}
        <div class="page" class:empty={onMap} in:rise={{ delay: 70 }} out:leave use:keepScroll={app.view}>
          {#if app.view === "start"}<Start />
          {:else if app.view === "results"}<Results />
          {:else if app.view === "timeline"}<Timeline />
          {:else if app.view === "episodes"}<Episodes />
          {:else if app.view === "discover"}<Discover />{/if}
        </div>
      {/key}
    </main>
  </div>
  {#if app.ui.filtersOpen && filterable && !bare}<FilterPanel />{/if}
  {#if floatingPanel}<Panel floating />{/if}
  <AudioBar />
  <Feedback />
  <FeedbackReminder />
{/if}

<style>
  /* The header spans the window on every page, at the same edges as over the map, so changing page
     moves nothing in it. Reading pages keep a measure: their content, not the shell, has a width. */
  .shell { display: flex; flex-direction: column; height: 100%; padding-inline: 16px; padding-block: 0 8px; }
  main { flex: 1; min-height: 0; display: grid; grid-template: minmax(0, 1fr) / minmax(0, 1fr); padding-block: 8px 0;
    width: 100%; max-width: 1680px; margin-inline: auto; }
  .shell.wide main { max-width: none; }
  .page { grid-area: 1 / 1; min-width: 0; min-height: 0; overflow: auto; }
  .page.empty { pointer-events: none; }
  /* Over the map only the controls take the pointer; the rest of the window belongs to the map. */
  .shell { position: relative; z-index: 1; }
  .shell.onmap, .onmap main { pointer-events: none; }
  .shell.onmap > :global(*:not(main)) { pointer-events: auto; }
  /* The map's own layer, under the pages. Hidden it keeps its size, so nothing is laid out again. */
  .maplayer { position: fixed; z-index: 0; inset: var(--map-top) 8px calc(8px + var(--bottom-room)) 8px;
    transition: opacity var(--slow) var(--ease) 60ms, transform var(--slow) var(--ease) 60ms, visibility 0s; }
  .maplayer.away { opacity: 0; transform: scale(0.985); visibility: hidden;
    transition: opacity var(--quick) ease-in, transform var(--quick) ease-in, visibility 0s linear var(--quick); }
  /* Coming from the home page the map waits until the topics have nearly reached their places, then
     comes in over them, and its controls follow one after another (0.5 s, 70 ms apart), as in the
     prototype. Going back it fades while the topics glide home. */
  .maplayer.arriving { transition-delay: 600ms; }
  .maplayer.arriving.born { animation: fade var(--slow) var(--ease) 600ms both; }
  /* After the longer passage: hidden until the scene hands over, then in over it (0.4 s), its
     controls rising one after another as the camera settles. */
  .maplayer.held { opacity: 0; transition: none; }
  .maplayer.unveiled { transition: opacity 400ms var(--ease); }
  .maplayer.unveiled :global(.chrome .scope), .maplayer.unveiled :global(.chrome .legend), .maplayer.unveiled :global(.view-controls) { animation: rise 0.5s var(--ease) both; animation-delay: 120ms; }
  .maplayer.unveiled :global(.chrome .legend) { animation-delay: 190ms; }
  .maplayer.unveiled :global(.view-controls) { animation-delay: 270ms; }
  .shell > :global(header) { transition: opacity 400ms var(--ease); }
  /* Hidden at once: the home page's header gives way to the map's in the same frame, and the map's
     must not show before the scene has handed over. */
  .shell.held > :global(header) { opacity: 0; pointer-events: none; transition: none; }
  .maplayer.arriving :global(.chrome .scope), .maplayer.arriving :global(.chrome .legend), .maplayer.arriving :global(.view-controls) { animation: rise 0.5s var(--ease) both; animation-delay: 820ms; }
  .maplayer.arriving :global(.chrome .legend) { animation-delay: 880ms; }
  .maplayer.arriving :global(.view-controls) { animation-delay: 960ms; }
  .maplayer.away.parting { transition: opacity var(--base) ease-in, transform var(--base) ease-in, visibility 0s linear var(--base); }
  /* The map's controls start below the floating header, or at the top in the full view. */
  @media (min-width: 761px) { .maplayer { inset: 0 0 var(--bottom-room) 0; --chrome-top: 66px; } .maplayer.bare { --chrome-top: 12px; } }
  .bare main { padding-block-start: 8px; }
  .state { max-width: 560px; margin: 15vh auto; padding-inline: 16px; color: var(--ink-2); }
  .state h1 { font-family: var(--font-read); font-size: 24px; color: var(--ink); }
  /* What is fixed at the bottom of the window leaves its room free. */
  :global(:root) { --bottom-room: var(--tabs-h); }
  :global(:root:has(.shell.audio)) { --bottom-room: calc(var(--tabs-h) + var(--audio-h) + 10px); }
  .shell { padding-block-end: calc(8px + var(--bottom-room)); }
  @media (max-width: 760px) { :global(:root) { --tabs-h: 56px; } .shell { padding-inline: 8px; } }
  /* The home page is the way in: no bar of pages at the bottom there, so no room kept for one. */
  @media (max-width: 760px) { :global(:root:has(header.gateway)) { --tabs-h: 0px; } }
  /* The map fills the window. The header floats over it as one glass bar, and the controls of the
     graph lie below it (GraphView), so the picture gets every pixel that is not a control. */
  @media (min-width: 761px) {
    .shell.immersive { position: relative; padding: 0; --chrome-top: 70px; }
    .shell.immersive main { position: absolute; inset: 0 0 var(--bottom-room) 0; padding: 0; z-index: 0; }
    .shell.immersive > :global(*:not(main)) { position: relative; z-index: 20; }
    .shell.immersive > :global(header) { margin-inline: 16px; pointer-events: none; }
    .shell.immersive > :global(header > *) { pointer-events: auto; }
    .shell.immersive { --chrome-top: 66px; }
    /* The full view hides only the header of the site; the map keeps its controls and details. */
    .shell.immersive.bare { --chrome-top: 12px; }
  }
</style>
