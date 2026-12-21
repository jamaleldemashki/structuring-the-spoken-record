<script lang="ts">
  // The analytical views: one page, one view at a time, each fetched when first opened.
  import { app } from "../../lib/state.svelte.ts";
  import { LENSES, lensLabel, loadCapabilities, loadLens, offered, withheld, type Capabilities, type Lens, type LensData } from "../../lib/discover/data.ts";
  import { rise } from "../../lib/motion.ts";
  import Tip from "./Tip.svelte";
  import Info from "./Info.svelte";
  import { lensHead } from "../../lib/discover/head.svelte.ts";
  import Atlas from "./Atlas.svelte";
  import Centuries from "./Centuries.svelte";
  import Genealogy from "./Genealogy.svelte";
  import Fingerprints from "./Fingerprints.svelte";
  import ConceptsInTime from "./ConceptsInTime.svelte";
  import Table from "./Table.svelte";

  // Only the views this archive supports are offered (capabilities.json); without a manifest, all of them.
  let caps = $state.raw<Capabilities | null | undefined>(undefined);
  loadCapabilities().then((c) => (caps = c));
  const lenses = $derived(caps === undefined ? LENSES : offered(caps));
  const missing = $derived(caps ? withheld(caps) : []);
  // An address that names a view this archive does not have opens the first one it does have.
  $effect(() => { if (caps && lenses.length && !lenses.some((l) => l.id === app.lens)) app.discover(lenses[0].id); });

  let loaded = $state.raw<{ lens: Lens; data: LensData[Lens] } | null>(null);
  let error = $state<string | null>(null);
  $effect(() => {
    const lens = app.lens;
    error = null;
    loadLens(lens).then((data) => { if (app.lens === lens) loaded = { lens, data }; }).catch((e: Error) => (error = e.message));
  });
  const ready = $derived(loaded && loaded.lens === app.lens ? loaded : null);
  // On a narrow window the row of views scrolls: keep the open one in sight.
  let tabs = $state<HTMLElement>();
  $effect(() => { tabs?.querySelector<HTMLElement>(`[data-lens="${app.lens}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" }); });
</script>

<div class="discover">
  <!-- The masthead: the views as a running head on a rule, and at its end what the open view claims,
       what it is and how it is computed. These stay put when the view changes. Each view places its own
       controls at the bottom left (ViewControls): floating on the Atlas, docked in the caption line
       of the views with a fixed layout. -->
  <div class="masthead">
    <nav class="lenses" aria-label="Views" bind:this={tabs}>
      {#each lenses as l}<button data-lens={l.id} aria-current={app.lens === l.id ? "page" : undefined} onclick={() => app.discover(l.id)}>{lensLabel(l, app.ds?.site.view_labels)}</button>{/each}
      {#if missing.length && lenses.length}
        <span class="withheld" title={missing.map((m) => `${lensLabel(m, app.ds?.site.view_labels)}: ${m.reason}`).join("\n")}>{missing.length} not available for this archive</span>
      {/if}
    </nav>
    <span class="aside">
      {#if ready && lensHead.claim}
        <span class="claim"><i style:background={lensHead.dot}></i>{lensHead.claim}</span>
        <Info label="About this view">
          <p class="lede">{lensHead.summary}</p>
          {@render lensHead.info?.()}
        </Info>
      {/if}
    </span>
  </div>
  {#if caps && !lenses.length}
    <div class="state none">
      <p>None of the views can be drawn for this archive.</p>
      <ul>{#each missing as m}<li><b>{lensLabel(m, app.ds?.site.view_labels)}</b>: {m.reason}</li>{/each}</ul>
    </div>
  {:else if error}<p class="state">{error}</p>
  {:else if !ready}<p class="state">Loading…</p>
  {:else}
    {#key ready.lens}
      <div class="lens" in:rise={{ y: 8, duration: 350 }}>
        {#if ready.lens === "atlas"}<Atlas data={ready.data as LensData["atlas"]} />
        {:else if ready.lens === "centuries"}<Centuries data={ready.data as LensData["centuries"]} />
        {:else if ready.lens === "genealogy"}<Genealogy data={ready.data as LensData["genealogy"]} />
        {:else if ready.lens === "fingerprints"}<Fingerprints data={ready.data as LensData["fingerprints"]} />
        {:else if ready.lens === "table"}<Table data={ready.data as LensData["table"]} />
        {:else}<ConceptsInTime data={ready.data as LensData["time"]} />{/if}
      </div>
    {/key}
  {/if}
  <Tip />
</div>

<style>
  .discover { display: flex; flex-direction: column; gap: 8px; height: 100%; min-height: 0; padding-block-end: 4px; }
  .masthead { display: flex; align-items: stretch; gap: 4px 20px; flex: none; margin: 0 2px; border-bottom: 1px solid var(--line); }
  /* The views as a running head: text, the open one in ink with a rule under it that meets the hairline.
     Keyboard focus has its own ring, so it is never mistaken for the open view. */
  .lenses { display: flex; gap: 22px; min-width: 0; overflow-x: auto; scrollbar-width: none; }
  .lenses::-webkit-scrollbar { display: none; }
  .lenses button { border: 0; background: none; padding: 0; min-height: 38px; font: 500 13.5px var(--font-ui); color: var(--ink-3); white-space: nowrap; cursor: pointer;
    box-shadow: inset 0 -2px 0 transparent; transition: color var(--quick), box-shadow var(--quick); }
  .lenses button:hover { color: var(--ink); }
  .lenses button[aria-current="page"] { color: var(--ink); box-shadow: inset 0 -2px 0 var(--ink); }
  .lenses button:focus-visible { outline: 2px solid var(--hue-1); outline-offset: -2px; border-radius: 4px; }
  .aside { margin-left: auto; display: flex; align-items: center; gap: 2px; min-width: 0; }
  /* The claim, said as a caption would: the serif's italic, with the dot of the view's colour. */
  .claim { display: inline-flex; align-items: center; gap: 7px; margin-right: 6px; font-family: var(--font-read); font-style: italic; font-size: 13.5px; color: var(--ink-2); white-space: nowrap; }
  .claim i { width: 7px; height: 7px; border-radius: 50%; flex: none; }
  .lede { font-family: var(--font-read); font-size: 15px; line-height: 1.5; color: var(--ink); margin: 0 0 14px !important; }
  .lens { position: relative; flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 8px; }
  .state { color: var(--ink-3); padding: 24px; }
  .none ul { margin: 8px 0 0; padding-left: 18px; line-height: 1.6; }
  .withheld { align-self: center; font: 12.5px var(--font-ui); color: var(--ink-3); white-space: nowrap; cursor: help; }
  @media (max-width: 900px) {
    .masthead { flex-wrap: wrap; border-bottom: 0; }
    .lenses { flex-basis: 100%; border-bottom: 1px solid var(--line); }
    .aside { margin-left: 0; flex-basis: 100%; }
    .claim { white-space: normal; }
  }
</style>
