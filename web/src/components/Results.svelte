<script module lang="ts">
  // Where the page was left, so that coming back to the same search finds it as it was.
  const memory = { text: "", scroll: 0, passages: 0, episodes: 0, groups: new Set<string>() };
</script>

<script lang="ts">
  // Everything found for what was typed, on one page, for a word and for a question. A topic opens
  // in the details beside the list, so the list stays where it is. An episode opens its transcript,
  // and a passage can be played here.
  import { app } from "../lib/state.svelte.ts";
  import { typeStyle } from "../lib/entityStyle.ts";
  import { formatDay, lifeLabel, plural } from "../lib/format.ts";
  import { parseQuestion } from "../lib/ask.ts";
  import { findPath } from "../lib/graph.ts";
  import type { ItemResult, PassageResult } from "../lib/results.ts";
  import Quote from "./Quote.svelte";
  import TypeMark from "./TypeMark.svelte";
  import MapMark from "./MapMark.svelte";

  const PASSAGE_STEP = 15, ITEM_STEP = 12, EPISODE_STEP = 10;
  const results = $derived(app.results!);
  const status = $derived(app.query!.status);
  const label = (id: string) => app.idx!.entity.get(id)?.label ?? id;
  const itemCount = $derived(results.groups.reduce((n, g) => n + g.items.length, 0));
  const nothing = $derived(!itemCount && !results.closeItems.length && !results.passages.length && !results.closePassages.length && !results.episodes.length);
  // The best match gets a card of its own when its name is exactly what was typed.
  const best = $derived(results.groups.flatMap((g) => g.items)
    .find((r) => !r.entity.generic && r.entity.label.toLowerCase() === results.text.trim().toLowerCase()) ?? null);
  const others = $derived(results.groups.map((g) => ({ ...g, items: g.items.filter((r) => r !== best) })).filter((g) => g.items.length));
  // Two names in one text ask how they connect.
  const named = $derived(parseQuestion(results.text, app.names).names.map((n) => n.entity));
  const chain = $derived(named.length >= 2 ? { a: named[0], b: named[1], path: findPath(app.allLinks, named[0].id, named[1].id) } : null);

  const text = $derived(results.text);
  const returning = memory.text === app.results?.text;
  let shownPassages = $state(returning ? memory.passages : PASSAGE_STEP), shownEpisodes = $state(returning ? memory.episodes : EPISODE_STEP);
  let openGroups = $state(returning ? memory.groups : new Set<string>());
  let page: HTMLElement;
  // A new search starts at the top with the lists collapsed. The same search again stays as it was.
  $effect(() => {
    const main = page?.closest(".page");
    if (memory.text === text) {
      if (main) requestAnimationFrame(() => main.scrollTo({ top: memory.scroll }));
      return;
    }
    memory.text = text;
    memory.scroll = 0;
    shownPassages = PASSAGE_STEP;
    shownEpisodes = EPISODE_STEP;
    openGroups = new Set();
    main?.scrollTo({ top: 0 });
  });
  $effect(() => { memory.passages = shownPassages; memory.episodes = shownEpisodes; memory.groups = openGroups; });
  $effect(() => {
    const main = page?.closest(".page");
    if (!main) return;
    const keep = () => { memory.scroll = main.scrollTop; };
    main.addEventListener("scroll", keep, { passive: true });
    return () => main.removeEventListener("scroll", keep);
  });

  // Why it is listed, when that is not plain from the marked words.
  function why(r: PassageResult): string {
    const parts = [...r.items.map(label), ...r.terms.map((t) => `“${t}”`)];
    if (!parts.length) return "Close in meaning";
    return parts.length > 1 ? `Has ${parts.join(", ")}` : "";
  }
</script>

<div class="results" bind:this={page}>
  <header class:hidden={!!best}>
    <h1 class="serif">{results.text}</h1>
    <p class="summary">
      {plural(itemCount + results.closeItems.length, "topic")} · {plural(results.passages.length, "passage")} · {plural(results.episodes.length, "episode")}
      {#if status === "meaning"}<span class="status">Looking for what is close in meaning…</span>
      {:else if status === "names"}<span class="status">Showing matches by name and word.</span>{/if}
    </p>
  </header>

  {#if nothing && status !== "meaning"}
    <p class="empty">Nothing found for this inside the current filters. Try another word, or widen the filters.</p>
  {/if}

  {#if best}
    <div class="best">
      <button class="what" onclick={() => app.selectEntity(best.entity.id)}>
        {#if best.entity.image}<img src={best.entity.image.thumb} alt="" loading="lazy" />{/if}
        <span>
          <span class="eyebrow"><TypeMark type={best.entity.type} />{typeStyle(best.entity.type).label}</span>
          <h1 class="serif name">{best.entity.label}</h1>
          <small>{[lifeLabel(best.entity.life), plural(best.passages, "passage"), plural(best.entity.episode_ids.length, "episode")].filter(Boolean).join(" · ")}</small>
        </span>
      </button>
      <button class="btn" onclick={() => app.openEntity(best.entity.id)}><MapMark size={22} />Explore in the map</button>
    </div>
  {:else if itemCount > 1 && !chain?.path}
    <div><button class="btn ghost" onclick={() => app.ask(results.text)} title="The topics recognised in your text and the chains between them"><MapMark size={22} />Show these in the map</button></div>
  {/if}

  {#if chain}
    <section class="chain">
      <h2 class="heading">How they connect</h2>
      {#if chain.path}
        <p class="steps">
          {#each chain.path.nodes as id, i (id)}
            <button class="topic" onclick={() => app.selectEntity(id)}><TypeMark type={app.idx!.entity.get(id)!.type} />{label(id)}</button>
            {#if i < chain.path.edges.length}
              {@const ed = chain.path.edges[i]}
              <button class="linkish" onclick={() => app.selectEdge(ed)}>{ed.kind === "relation" ? ed.label : "discussed together"}</button>
            {/if}
          {/each}
        </p>
        <button class="btn" title="The chain between them and what both are connected to" onclick={() => app.exploreTogether(chain.a.id, chain.b.id)}>See what they share</button>
      {:else}
        <p class="empty">{chain.a.label} and {chain.b.label} are not linked inside the current filters.</p>
      {/if}
    </section>
  {/if}

  <div class="columns">
    <div class="main">
  {#if others.length}
    <section>
      <h2 class="heading">Topics <span class="n">{others.reduce((n, g) => n + g.items.length, 0)}</span></h2>
      {#each others as g (g.type)}
        {@const open = openGroups.has(g.type)}
        <div class="group">
          <span class="glabel">{g.label}</span>
          <span class="topics">
            {#each open ? g.items : g.items.slice(0, ITEM_STEP) as r (r.entity.id)}{@render item(r)}{/each}
            {#if g.items.length > ITEM_STEP}
              <button class="linkish" onclick={() => { openGroups = new Set(open ? [...openGroups].filter((t) => t !== g.type) : [...openGroups, g.type]); }}>
                {open ? "Show fewer" : `Show all ${g.items.length}`}</button>
            {/if}
          </span>
        </div>
      {/each}
    </section>
  {/if}

  {#if results.closeItems.length}
    <section>
      <h2 class="heading">Close in meaning <span class="n">{results.closeItems.length}</span></h2>
      <span class="topics">{#each results.closeItems as r (r.entity.id)}{@render item(r)}{/each}</span>
    </section>
  {/if}
      {#if results.passages.length}
        <section>
          <h2 class="heading">What was said <span class="n">{results.passages.length} passages</span></h2>
          {#each results.passages.slice(0, shownPassages) as r, i (r.id)}
            <!-- The reason is said once for a run of passages that share it, not above each. -->
            {#if why(r) && (i === 0 || why(results.passages[i - 1]) !== why(r))}<p class="why">{why(r)}</p>{/if}
            <Quote passageId={r.id} ranges={r.ranges.slice(0, 2)} radius={110} />
          {/each}
          {#if results.passages.length > shownPassages}
            <button class="btn ghost more" onclick={() => (shownPassages += PASSAGE_STEP)}>Show {Math.min(PASSAGE_STEP, results.passages.length - shownPassages)} more</button>
          {/if}
        </section>
      {/if}
      {#if results.closePassages.length}
        <section>
          <h2 class="heading">Close in meaning, without the words</h2>
          {#each results.closePassages as r (r.id)}<Quote passageId={r.id} ranges={[]} radius={110} />{/each}
        </section>
      {/if}
    </div>
    {#if results.episodes.length}
      <aside>
        <h2 class="heading">Episodes <span class="n">{results.episodes.length}</span></h2>
        {#each results.episodes.slice(0, shownEpisodes) as r (r.episode.id)}
          <button class="episode" onclick={() => app.readEpisode(r.episode.id)}>
            <span class="source"><span class="code">{r.episode.code}</span><span class="code">{formatDay(r.episode.date)}</span></span>
            <b class="serif">{r.episode.title}</b>
            <small>{r.inTitle ? "In the title" : ""}{r.inTitle && r.passages ? " · " : ""}{r.passages ? plural(r.passages, "passage") : ""}</small>
          </button>
        {/each}
        {#if results.episodes.length > shownEpisodes}
          <button class="btn ghost more" onclick={() => (shownEpisodes += EPISODE_STEP)}>Show more episodes</button>
        {/if}
      </aside>
    {/if}
  </div>
</div>

{#snippet item(r: ItemResult)}
  <button class="topic" class:meaning={r.score !== undefined} onclick={() => app.selectEntity(r.entity.id)}
    title={r.score !== undefined ? "Close in meaning" : r.readAs ? `“${r.readAs}” read as ${r.entity.label}` : undefined}>
    <TypeMark type={r.entity.type} />{r.entity.label}<small>{r.passages}</small>
  </button>
{/snippet}

<style>
  .results { max-width: 1120px; margin: 0 auto; padding-block: 18px 48px; display: flex; flex-direction: column; gap: 30px; }
  header { display: flex; flex-direction: column; gap: 2px; }
  h1 { font-size: clamp(30px, 3.6vw, 42px); font-weight: 600; margin: 0; line-height: 1.1; letter-spacing: -0.015em; text-wrap: balance; }
  .summary { margin: 6px 0 0; color: var(--ink-3); font-size: 13px; font-variant-numeric: tabular-nums; }
  .status { color: var(--ink-3); margin-left: 8px; }
  /* The topic that is exactly what was typed: its portrait, its name in the serif, and the one filled button of the page. */
  .best { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px 20px; padding-bottom: 22px; border-bottom: 1px solid var(--line); }
  .what { display: flex; align-items: center; gap: 14px; border: 0; background: none; padding: 0; cursor: pointer; text-align: left; font: inherit; color: inherit; min-width: 0; }
  .what > span { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
  .what:hover .name { text-decoration: underline; text-underline-offset: 3px; text-decoration-thickness: 1px; }
  .what img { width: 64px; height: 64px; border-radius: 50%; object-fit: cover; object-position: top; background: var(--surface-2); }
  .what .name { font-size: clamp(30px, 3.6vw, 42px); line-height: 1.1; }
  .what img { width: 84px; height: 84px; }
  header.hidden { display: none; }
  .what small, .episode small { color: var(--ink-3); font-size: 12px; }
  .chain .steps { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; margin: 0 0 8px; }
  .group { display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: 2px 16px; align-items: baseline; padding-block: 4px; }
  .glabel { font-size: 12.5px; color: var(--ink-3); text-transform: capitalize; padding-top: 3px; }
  .group .linkish { align-self: center; }
  .columns { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 56px; align-items: start; }
  .main { max-width: 720px; display: flex; flex-direction: column; gap: 30px; }
  .why { margin: 14px 0 -6px; font-size: 12.5px; color: var(--ink-3); }
  /* One line between passages, under each, so the reason above a passage stays with it. */
  .main :global(.quote) { border-top: 0; padding-block: 14px 18px; border-bottom: 1px solid var(--line); }
  .more { margin-top: 10px; }
  .episode { display: flex; flex-direction: column; gap: 3px; width: 100%; text-align: left; border: 0; border-top: 1px solid var(--line); background: none; padding: 12px 0; cursor: pointer; color: inherit; font: inherit; }
  .episode .source { cursor: inherit; gap: 10px; }
  .episode b { font-weight: 600; font-size: 14.5px; line-height: 1.3; }
  .episode:hover b { text-decoration: underline; text-underline-offset: 3px; text-decoration-thickness: 1px; }
  aside { position: sticky; top: 0; }
  @media (max-width: 860px) {
    .columns { grid-template-columns: minmax(0, 1fr); }
    aside { position: static; grid-row: 1; }
    .group { grid-template-columns: minmax(0, 1fr); }
  }
</style>
