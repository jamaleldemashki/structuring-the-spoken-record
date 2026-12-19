<script lang="ts">
  // The legend and the switches are one thing: each type and kind of connection, with what it looks
  // like and how many are drawn, and a click to switch it on or off. Types that are off by default
  // wait behind one button, so the row stays short.
  import { app } from "../lib/state.svelte.ts";
  import { allTypes, EPISODE_TYPE } from "../lib/entityStyle.ts";
  import type { GraphSpec } from "../lib/graph.ts";
  import TypeMark from "./TypeMark.svelte";

  let { spec }: { spec: GraphSpec } = $props();
  const f = $derived(app.filters!);
  const counts = $derived.by(() => {
    const n = new Map<string, number>();
    for (const node of spec.nodes) n.set(node.type, (n.get(node.type) ?? 0) + 1);
    return n;
  });
  let allOpen = $state(false);
  const rare = $derived(allTypes().filter((t) => !t.visibleByDefault && !f.types.has(t.type)));
  const shownTypes = $derived(allTypes().filter((t) => allOpen || t.visibleByDefault || f.types.has(t.type)));
  function toggle(type: string) {
    const next = new Set(f.types);
    if (!next.delete(type)) next.add(type);
    app.setFilters({ types: next });
  }
</script>

<div class="legend" class:open={allOpen} role="group" aria-label="What is drawn. Click to switch on or off.">
  <button class="key ep" aria-pressed={f.episodes} aria-label="Episodes" title="{f.episodes ? 'Hide' : 'Show'} the episodes and the time axis" onclick={() => app.setFilters({ episodes: !f.episodes })}>
    <TypeMark type={EPISODE_TYPE} /><span class="name">Episodes</span>{#if f.episodes}<small>{counts.get(EPISODE_TYPE) ?? 0}</small>{/if}
  </button>
  {#each shownTypes as t (t.type)}
    <button class="key" aria-pressed={f.types.has(t.type)} aria-label="{t.label}{f.types.has(t.type) ? `, ${counts.get(t.type) ?? 0}` : ''}" title="{f.types.has(t.type) ? 'Hide' : 'Show'} {t.plural}" onclick={() => toggle(t.type)}>
      <TypeMark type={t.type} /><span class="name">{t.label}</span>{#if f.types.has(t.type)}<small>{counts.get(t.type) ?? 0}</small>{/if}
    </button>
  {/each}
  <!-- With no rarer types it only exists for the shortest step, where it holds the Episodes switch. -->
  {#if rare.length || allOpen || !f.episodes}
    <button class="key more" class:bare={!rare.length && !allOpen} aria-expanded={allOpen} onclick={() => (allOpen = !allOpen)}>{#if allOpen}Fewer{:else}<span class="name">{rare.length} more</span><span class="short">{rare.length + (f.episodes ? 0 : 1)} more</span>{/if}</button>
  {/if}
  <i class="gap"></i>
  <button class="key" aria-pressed={f.showRelations} aria-label="Named relation" title="A relation named in the podcast, for example 'wrote' or 'influenced'. A solid line was checked against the transcript." onclick={() => app.setFilters({ showRelations: !f.showRelations })}>
    <span class="flow" aria-hidden="true"></span><span class="line">Named relation</span>
  </button>
  <button class="key" aria-pressed={f.showCoDiscussed} aria-label="Discussed together" title="Discussed in the same passages. This says nothing about how the two are related." onclick={() => app.setFilters({ showCoDiscussed: !f.showCoDiscussed })}>
    <span class="thread" aria-hidden="true"></span><span class="line">Discussed together</span>
  </button>
</div>

<style>
  .legend { display: flex; flex-wrap: wrap; align-items: center; gap: 1px 2px; padding: 3px 8px; border-bottom: 1px solid var(--line); font-size: 12.5px; }
  .key { display: inline-flex; align-items: center; gap: 7px; border: 0; background: none; border-radius: 10px; padding: 5px 9px; transition: opacity var(--quick), background-color var(--quick); cursor: pointer; color: var(--ink-2); white-space: nowrap; font-size: 12.5px; }
  .key:hover { background: var(--surface-2); color: var(--ink); }
  .key small { font-family: var(--font-data); font-size: 11.5px; color: var(--ink-3); }
  /* What is switched off stays there, faded, to be switched on again. */
  .key[aria-pressed="false"] { opacity: 0.4; }
  .key :global(i.ellipse) { box-shadow: 0 0 8px var(--c, transparent); }
  /* A named relation: light flowing from one end to the other, as on the map. */
  .flow { position: relative; width: 26px; height: 2px; border-radius: 1px; background: var(--edge-relation); opacity: 0.8; overflow: hidden; }
  .flow::after { content: ""; position: absolute; top: -1px; left: 0; width: 4px; height: 4px; border-radius: 50%; background: var(--ink); animation: flow 1.6s linear infinite; }
  @keyframes flow { from { transform: translateX(-4px); } to { transform: translateX(26px); } }
  .thread { width: 26px; height: 1px; background: var(--ink-3); opacity: 0.5; }
  .more { color: var(--ink-3); text-decoration: underline; text-underline-offset: 3px; text-decoration-color: var(--line); }
  .gap { flex: 1; }
  /* Shorter steps, set by the map (data-compact) so the row fits beside the scope: first without the
     counts, then without the names of the lines (their samples stay), then tighter, with the Episodes
     switch behind "more" while it is off. The names of the types always stay: colour alone would not
     tell them apart. Each key keeps its tooltip and its accessible name. */
  .short { display: none; }
  .legend:global([data-compact="1"]) small, .legend:global([data-compact="2"]) small, .legend:global([data-compact="3"]) small { display: none; }
  .legend:global([data-compact="2"]) .line, .legend:global([data-compact="3"]) .line { display: none; }
  .legend:global([data-compact="2"]) .key, .legend:global([data-compact="3"]) .key { padding: 5px 7px; gap: 6px; }
  .legend:global([data-compact="3"]):not(.open) .ep[aria-pressed="false"] { display: none; }
  .legend:global([data-compact="3"]) .more .name { display: none; }
  .legend:global([data-compact="3"]) .more .short { display: inline; }
  .more.bare { display: none; }
  .legend:global([data-compact="3"]) .more.bare { display: inline-flex; }
  /* On a phone the row stays one line high and moves sideways, the graph needs the height. */
  @media (max-width: 760px) { .legend { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; } .legend::-webkit-scrollbar { display: none; } .gap { flex: none; width: 8px; } }
</style>
