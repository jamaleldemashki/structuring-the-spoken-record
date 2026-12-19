<script lang="ts">
  import { enterMap } from "../lib/sky.svelte.ts";
  import { untrack } from "svelte";
  import { app } from "../lib/state.svelte.ts";
  import TypeMark from "./TypeMark.svelte";
  import { typeVar } from "../lib/entityStyle.ts";
  import { pop } from "../lib/motion.ts";
  import { formatTime, highlight, lifeLabel, formatDay } from "../lib/format.ts";
  import { searchArchive, type PassageHit } from "../lib/search.ts";
  import type { Entity, Episode } from "../lib/types.ts";

  // The home page shows a large search field, the header a normal one. With onpick the field only
  // looks for topics and hands the chosen one over (adding to an exploration, finding a connection).
  // onlight hears which topics match while typing, so the home page can light them up behind the field;
  // onshown hears when the list opens and closes, so the page around it can step back.
  let { large = false, compact = false, placeholder, onpick, onlight, onshown }:
    { large?: boolean; compact?: boolean; placeholder?: string; onpick?: (e: Entity) => void; onlight?: (ids: string[]) => void; onshown?: (shown: boolean) => void } = $props();

  let query = $state("");
  let active = $state(0);
  // The list is open while the field is in use. The text stays when it closes.
  let open = $state(false);
  let input: HTMLInputElement;
  let list = $state<HTMLElement>();
  const uid = `search-${Math.random().toString(36).slice(2, 8)}`;
  const shown = $derived(open && !!query.trim());
  $effect(() => { onshown?.(shown); });
  $effect(() => () => onshown?.(false));
  // The list ends above the bottom of the window and scrolls inside, so the page never grows under it.
  let room = $state(560);
  $effect(() => {
    if (!shown || !input) return;
    const measure = () => (room = Math.max(220, Math.min(large ? 560 : 520, window.innerHeight - input.getBoundingClientRect().bottom - 24)));
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  });
  // The row chosen with the arrow keys stays in sight. The list scrolls, never the page under it
  // (scrollIntoView would move every scrolling ancestor).
  $effect(() => {
    void active;
    const row = shown ? list?.querySelector<HTMLElement>(".on") : null;
    if (!row || !list) return;
    const box = list.getBoundingClientRect(), r = row.getBoundingClientRect(), foot = list.querySelector<HTMLElement>(".all:not(.on)")?.offsetHeight ?? 0;
    if (r.top < box.top + 6) list.scrollTop -= box.top + 6 - r.top;
    else if (r.bottom > box.bottom - 6 - foot) list.scrollTop += r.bottom - (box.bottom - 6 - foot);
  });

  // On the results page the field keeps what was searched for, so it can be changed.
  $effect(() => {
    if (onpick || large) return;
    if (app.view === "results" && app.query) query = untrack(() => (query === "" || !open ? app.query!.text : query));
    // Leaving the results, the text of that search is no longer what is on screen.
    else if (untrack(() => query === app.query?.text)) query = "";
  });

  const groups = $derived((app.ds && app.idx ? searchArchive(app.ds, app.idx, query) : []).filter((g) => !onpick || g.kind === "entities"));
  // Enter opens the results page, for a word and for a question alike. Choosing a row opens that row.
  const everything = $derived(!onpick && query.trim() ? { text: query.trim() } : null);
  type Row = { kind: "all"; item: { text: string } } | { kind: "entity"; item: Entity } | { kind: "episode"; item: Episode } | { kind: "passage"; item: PassageHit };
  // All results in display order, so the arrow keys move through every group.
  const rows = $derived([...(everything ? [{ kind: "all", item: everything } as Row] : []), ...groups.flatMap((g): Row[] =>
    g.kind === "entities" ? g.items.map((item) => ({ kind: "entity", item }))
    : g.kind === "episodes" ? g.items.map((item) => ({ kind: "episode", item }))
    : g.items.map((item) => ({ kind: "passage", item })))]);
  const rowIndex = (item: object) => rows.findIndex((r) => r.item === item);
  $effect(() => {
    if (!onlight) return;
    const topics = groups.find((g) => g.kind === "entities");
    onlight(query.trim() && topics ? topics.items.map((e) => (e as Entity).id) : []);
  });

  function done() {
    query = "";
    open = false;
    input.blur();
  }

  function choose(row: Row) {
    if (row.kind === "all") {
      void app.search(row.item.text);
      open = false;
      input.blur();
      return;
    }
    // On the home page (the large field) a name opens its exploration by the passage into the map.
    if (row.kind === "entity") (onpick ?? ((e: Entity) => (large ? enterMap(() => app.openEntity(e.id), list?.querySelector(".on")) : app.openEntity(e.id))))(row.item);
    else if (row.kind === "episode") app.readEpisode(row.item.id);
    else app.readPassage(row.item.passage.id);
    done();
  }

  function onkey(ev: KeyboardEvent) {
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      active = (active + (ev.key === "ArrowDown" ? 1 : -1) + rows.length) % Math.max(1, rows.length);
    } else if (ev.key === "Enter" && rows[active]) choose(rows[active]);
    else if (ev.key === "Escape") { if (open) open = false; else query = ""; }
  }

  const episodes = (e: Entity) => `${e.episode_ids.length} ${e.episode_ids.length === 1 ? "episode" : "episodes"}`;
</script>

<svelte:window onkeydown={(e) => { if (!onpick && (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); input.focus(); } }} />

<div class="search" class:large class:compact onfocusout={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) open = false; }}>
  {#if !compact}<svg width={large ? 20 : 15} height={large ? 20 : 15} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>{/if}
  <input bind:this={input} bind:value={query} oninput={() => { active = 0; open = true; }} onfocus={() => (open = true)} onkeydown={onkey} type="search"
    placeholder={placeholder ?? app.ds!.site.search_placeholder} aria-label={onpick ? placeholder : "Search the archive"} autocomplete="off"
    role="combobox" aria-autocomplete="list" aria-expanded={shown} aria-controls={uid} aria-activedescendant={shown && rows[active] ? `${uid}-${active}` : undefined} />
  {#if shown}
    <div class="results" id={uid} bind:this={list} role="listbox" aria-label="Search results" style:max-height="{room}px" transition:pop>
      {#if !groups.length}<p class="none">No topic, episode or passage matches <b>{query.trim()}</b>.</p>{/if}
      {#each groups as g (g.label)}
        <div class="group">
          <span class="glabel">{g.label}</span>
          {#if g.kind === "entities"}
            {#each g.items as e (e.id)}
              <button role="option" id="{uid}-{rowIndex(e)}" aria-selected={rowIndex(e) === active} class:on={rowIndex(e) === active}
                onmouseenter={() => (active = rowIndex(e))} onclick={() => choose({ kind: "entity", item: e })}>
                {#if e.image}<img src={e.image.thumb} alt="" loading="lazy" style:--c={typeVar(e.type)} />
                {:else}<span class="mark"><TypeMark type={e.type} size={14} /></span>{/if}
                <span class="text"><b>{e.label}</b><small>{[lifeLabel(e.life), episodes(e)].filter(Boolean).join(" · ")}</small></span>
              </button>
            {/each}
          {:else if g.kind === "episodes"}
            {#each g.items as ep (ep.id)}
              <button role="option" id="{uid}-{rowIndex(ep)}" aria-selected={rowIndex(ep) === active} class:on={rowIndex(ep) === active}
                onmouseenter={() => (active = rowIndex(ep))} onclick={() => choose({ kind: "episode", item: ep })}>
                <span class="code">{ep.code}</span>
                <span class="text"><b>{ep.title}</b><small>{formatDay(ep.date)}</small></span>
              </button>
            {/each}
          {:else}
            <!-- The play mark opens the passage in its episode and plays it there, so the words can be followed. -->
            {#each g.items as hit (hit.passage.id)}
              <div class="line" class:on={rowIndex(hit) === active}>
                <button role="option" id="{uid}-{rowIndex(hit)}" aria-selected={rowIndex(hit) === active} class="quote"
                  onmouseenter={() => (active = rowIndex(hit))} onclick={() => choose({ kind: "passage", item: hit })}>
                  <span class="text">
                    <q>{#each highlight(hit.passage.text!, [hit], 60) as s}{#if s.mark}<mark>{s.text}</mark>{:else}{s.text}{/if}{/each}</q>
                    <small>{hit.episode.code}{hit.passage.start_s === null ? "" : ` · ${formatTime(hit.passage.start_s)}`}</small>
                  </span>
                </button>
                {#if hit.episode.audio_url}<button class="play" aria-label="Listen" onclick={() => { app.readPassage(hit.passage.id); app.playPassage(hit.passage.id); done(); }}></button>{/if}
              </div>
            {/each}
          {/if}
        </div>
      {/each}
      {#if everything}
        <button role="option" id="{uid}-{rowIndex(everything)}" aria-selected={rowIndex(everything) === active} class="all" class:on={rowIndex(everything) === active}
          onmouseenter={() => (active = rowIndex(everything))} onclick={() => choose({ kind: "all", item: everything })}>
          <span>All results for <b>{everything.text}</b></span><kbd class="enter">Enter</kbd>
        </button>
      {/if}
    </div>
  {/if}
</div>

<style>
  /* A rounded glass field. On the home page it is large and glows a little when in use. */
  .search { position: relative; flex: 1 1 260px; max-width: 460px; }
  input { width: 100%; height: 42px; padding: 0 14px 0 38px; border-radius: 14px; border: 1px solid var(--line); outline: none;
    background: var(--glass); backdrop-filter: blur(14px) saturate(1.2); -webkit-backdrop-filter: blur(14px) saturate(1.2); box-shadow: var(--shadow-s);
    transition: border-color var(--quick), box-shadow var(--slow) var(--ease); }
  input:focus { border-color: color-mix(in srgb, var(--hue-1) 55%, transparent); box-shadow: var(--shadow-s), 0 0 0 5px color-mix(in srgb, var(--hue-1) 14%, transparent); }
  input::-webkit-search-cancel-button { display: none; }
  .search > svg { position: absolute; z-index: 1; pointer-events: none; left: 13px; top: 21px; transform: translateY(-50%); color: var(--ink-3); }
  .large { max-width: 640px; width: 100%; flex: none; }
  .compact { flex: 1 1 auto; max-width: none; }
  .compact input { height: 30px; padding: 0 12px; font-size: 12.5px; border-radius: 10px; box-shadow: none; }
  .compact .results { left: auto; right: 0; }
  .large input { height: 60px; padding: 0 24px 0 52px; font-size: 17px; border-radius: 30px; box-shadow: var(--shadow); }
  .large input:focus { box-shadow: var(--shadow), 0 0 0 6px color-mix(in srgb, var(--hue-1) 14%, transparent); }
  .large > svg { left: 20px; top: 30px; }
  /* The list is a solid sheet: nothing behind it, card, sky or name, may show through the text.
     A trace of blur only softens the edge where the sheet meets the page. */
  .results { position: absolute; z-index: 30; top: calc(100% + 8px); left: 0; right: 0;
    background: color-mix(in srgb, var(--surface) 97%, transparent); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px);
    border: 1px solid var(--line); border-radius: 16px; box-shadow: var(--shadow); padding: 6px; overflow: auto; overscroll-behavior: contain;
    min-width: min(420px, 90vw); }
  .large .results { top: calc(100% + 10px); border-radius: 22px; padding: 8px; text-align: left;
    box-shadow: 0 1px 0 color-mix(in srgb, var(--ink) 4%, transparent), 0 24px 60px -18px color-mix(in srgb, var(--ink) 28%, transparent); }
  .large .glabel { padding: 10px 12px 4px; }
  .large button[role="option"] { padding: 9px 12px; }
  .none { margin: 0; padding: 12px 12px 8px; color: var(--ink-2); font-size: 13.5px; overflow-wrap: anywhere; }
  .none b { color: var(--ink); font-weight: 600; }
  .group + .group { border-top: 1px solid var(--line); margin-top: 4px; padding-top: 4px; }
  .glabel { display: flex; align-items: center; gap: 6px; padding: 6px 8px 2px; font-size: 10.5px; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.08em; color: var(--ink-3); }
  button[role="option"] { display: flex; width: 100%; align-items: center; gap: 12px; padding: 8px 10px; border: 0; background: none;
    border-radius: 12px; transition: background-color var(--quick); text-align: left; cursor: pointer; color: inherit; font: inherit; }
  button.on, .line.on { background: color-mix(in srgb, var(--hue-1) 11%, transparent); }
  img, .mark { width: 28px; height: 28px; flex: none; }
  img { border-radius: 50%; object-fit: cover; object-position: top; background: var(--surface-2); box-shadow: 0 0 0 2px var(--surface), 0 0 0 3.5px var(--c, var(--line)); }
  .mark { display: grid; place-items: center; }
  .text { display: flex; flex-direction: column; min-width: 0; }
  .text b { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  small { color: var(--ink-3); font-size: 12px; }
  .code { flex: none; width: 64px; font-family: var(--font-data); font-size: 11px; color: var(--ink-3); }
  .line { display: flex; align-items: center; border-radius: 12px; }
  .quote q { font-family: var(--font-read); font-size: 13.5px; line-height: 1.45; color: var(--ink-2); }
  mark { background: var(--mark); color: var(--ink); border-radius: 2px; }
  .play { flex: none; border: 1px solid var(--line); background: var(--surface); border-radius: 999px; width: 28px; height: 28px;
    margin-right: 6px; cursor: pointer; font-size: 10px; color: var(--ink-2); }
  .play:hover { color: var(--ink); border-color: var(--ink-3); }
  .results .all { position: sticky; bottom: -6px; display: flex; align-items: center; justify-content: space-between; gap: 10px; width: 100%; margin-top: 6px; padding: 9px 10px;
    border: 0; border-top: 1px solid var(--line); background: var(--surface); color: inherit; font: inherit; cursor: pointer; text-align: left; }
  .results .all.on { background: var(--surface-2); }
  .results .all b { font-weight: 600; }
  .enter { font-family: var(--font-data); font-size: 11px; color: var(--ink-3); border: 1px solid var(--line); border-radius: 4px; padding: 0 5px; }
</style>
