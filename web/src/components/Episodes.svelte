<script lang="ts">
  import { app } from "../lib/state.svelte.ts";
  import { reducedMotion } from "../lib/motion.ts";
  import { episodeVisible } from "../lib/filters.ts";
  import { formatDay, formatTime, plural } from "../lib/format.ts";
  import { formatMonth } from "../lib/timeAxis.ts";
  import { player } from "../lib/player.svelte.ts";
  import { follower, runs, timedWords, wordAt } from "../lib/follow.ts";
  import BackToResults from "./BackToResults.svelte";
  import Quote from "./Quote.svelte";
  import PlayButton from "./PlayButton.svelte";
  import TypeMark from "./TypeMark.svelte";
  import MapMark from "./MapMark.svelte";
  import { twoLineWidth } from "../lib/format.ts";

  const ds = $derived(app.ds!);
  const idx = $derived(app.idx!);
  const episodes = $derived([...ds.episodes].sort((a, b) => (a.date ?? "").localeCompare(b.date ?? "")));
  const current = $derived(app.episode ? idx.episode.get(app.episode) ?? null : null);
  const passages = $derived(current ? ds.passages.filter((p) => p.episode_id === current.id).sort((a, b) => a.index - b.index) : []);
  // The items the open episode discusses most, shown in its header.
  const topEntities = $derived(current ? ds.entities.filter((e) => e.episode_ids.includes(current.id) && !e.generic && app.filters!.types.has(e.type))
    .sort((a, b) => b.mention_count - a.mention_count).slice(0, 8) : []);
  // The passage in the middle of the screen, and what is close to it in other episodes. Openings
  // of episodes are left out, since they sound alike in every episode.
  let readingNow = $state<string | null>(null);
  const related = $derived(readingNow ? ds.related.filter((r) => r.source === readingNow && app.vp.has(r.target) && idx.passage.get(r.target)!.index > 0 && idx.passage.get(r.source)!.index > 0)
    .sort((a, b) => b.score - a.score).slice(0, 3) : []);
  const readingStart = $derived(readingNow ? idx.passage.get(readingNow)?.start_s ?? null : null);
  const readingAt = $derived(readingStart === null ? "" : formatTime(readingStart));
  // An archive without this kind of finding has no column for it, and text and times can be missing too.
  const hasRelated = $derived(ds.related.length > 0);
  const hasTimes = $derived(passages.some((p) => p.start_s !== null));
  const hasText = $derived(passages.some((p) => p.text));

  // The strip of episodes: one row, old to new from left to right, however many there are. The
  // slider above it moves along the row, and the row keeps only what is needed to recognise
  // an episode. What it discusses is in the header of the open episode.
  let strip: HTMLDivElement;
  let reader = $state<HTMLDivElement>();
  let stripHeight = $state(0);
  let find = $state("");
  // How far along the row we are, from 0 to 1000.
  let along = $state(0);
  const shown = $derived.by(() => {
    const q = find.trim().toLowerCase();
    return q ? episodes.filter((ep) => `${ep.code} ${ep.title} ${ep.date ?? ""} ${formatDay(ep.date)}`.toLowerCase().includes(q)) : episodes;
  });
  const middle = $derived(shown[Math.round((along / 1000) * (shown.length - 1))]);
  const motion = () => (reducedMotion() ? "auto" : "smooth") as ScrollBehavior;
  const moveAlong = (x: number) => { strip.scrollLeft = (x / 1000) * (strip.scrollWidth - strip.clientWidth); };
  const readPosition = () => {
    const room = strip.scrollWidth - strip.clientWidth;
    along = room > 0 ? (strip.scrollLeft / room) * 1000 : 0;
  };

  // Clicking an episode opens it and brings its text up under the strip.
  function open(id: string) {
    app.episode = id;
    app.reading = null;
    requestAnimationFrame(() => reader?.scrollIntoView({ behavior: motion(), block: "start" }));
  }

  // Keep the open episode's card in view of the row, wherever it was opened from. Only the row
  // moves here, not the page.
  $effect(() => {
    const id = app.episode;
    void shown;
    requestAnimationFrame(() => {
      const card = strip?.querySelector<HTMLElement>(`[data-episode="${CSS.escape(id ?? "")}"]`);
      if (!card) return;
      const left = card.offsetLeft - strip.offsetLeft, right = left + card.offsetWidth;
      if (left < strip.scrollLeft || right > strip.scrollLeft + strip.clientWidth)
        strip.scrollTo({ left: left - (strip.clientWidth - card.offsetWidth) / 2, behavior: motion() });
      readPosition();
    });
  });

  // A thin band across the middle of the screen: whichever passage crosses it is being read. Until
  // one does, that is the first passage of the episode.
  $effect(() => {
    readingNow = passages[0]?.id ?? null;
    const seen = new IntersectionObserver((entries) => {
      for (const en of entries) if (en.isIntersecting) readingNow = en.target.id.slice(4);
    }, { rootMargin: "-45% 0px -50% 0px" });
    for (const el of document.querySelectorAll(".read .psg")) seen.observe(el);
    return () => seen.disconnect();
  });

  // The passage being listened to is the one being read, and so it is marked too.
  $effect(() => {
    const id = player.passageId;
    if (id && passages.some((p) => p.id === id)) readingNow = id;
  });

  // Arriving from a quote: bring that passage into view and mark it.
  $effect(() => {
    const id = app.reading;
    if (id && current) requestAnimationFrame(() => document.getElementById(`psg-${id}`)?.scrollIntoView({ block: "center" }));
  });

  // Mentions per passage of the open episode, collected once instead of once per passage.
  const mentionsIn = $derived.by(() => {
    const out = new Map<string, { start: number; end: number; id: string }[]>(passages.map((p) => [p.id, []]));
    for (const e of ds.entities) {
      if (!app.filters!.types.has(e.type)) continue;
      for (const o of e.occurrences) out.get(o.passage_id)?.push({ start: o.start, end: o.end, id: e.id });
    }
    for (const list of out.values()) list.sort((a, b) => a.start - b.start);
    return out;
  });

  // Following the audio: the words of the passage being played, with their estimated times,
  // and the word spoken now. Playing stops at the end of the passage, so only that passage
  // is followed.
  const words = $derived(new Map(passages.map((p) => [p.id, timedWords(p)])));
  const spoken = $derived.by(() => {
    const pid = player.passageId;
    if (!pid || !words.has(pid)) return null;
    const w = wordAt(words.get(pid)!, player.now);
    return w >= 0 ? { pid, w } : null;
  });

  const follow = follower();
  $effect(() => { if (spoken) follow(document.querySelector(".read .now")); });

  // Clicking a word in the passage being played jumps the audio there.
  function seekWord(pid: string, w: number) {
    const word = words.get(pid)?.[w];
    if (word) player.seek(word.t0);
  }

  // Each card in the strip is as wide as its title needs to fit on two lines (196 to 320 px), measured
  // with the title's own font once the fonts have loaded; at a fixed 196 px four titles were cut off.
  let cardWidths = $state(new Map<string, number>());
  $effect(() => {
    const row = strip, list = shown;
    if (!row) return;
    let alive = true;
    document.fonts.ready.then(() => {
      const b = row.querySelector(".ep b");
      if (!alive || !b) return;
      const ctx = document.createElement("canvas").getContext("2d")!;
      const st = getComputedStyle(b);
      ctx.font = `${st.fontWeight} ${st.fontSize} ${st.fontFamily}`;
      cardWidths = new Map(list.map((ep) => [ep.id, twoLineWidth(ep.title, (t) => ctx.measureText(t).width, 196, 320)]));
    });
    return () => { alive = false; };
  });
</script>

<div class="episodes" style:--strip-h="{stripHeight}px">
<nav class="strip" aria-label="Episodes" bind:clientHeight={stripHeight}>
  <div class="bar">
    <BackToResults />
    <input class="find text-field" type="search" bind:value={find} placeholder="Find an episode by number, title or date" aria-label="Find an episode" />
    <span class="note count">{shown.length === episodes.length ? `${episodes.length} episodes` : `${shown.length} of ${episodes.length}`}</span>
    {#if shown.length > 1}
      <span class="scrub">
        <span class="note">{shown[0].date ? formatMonth(shown[0].date.slice(0, 7)) : ""}</span>
        <input type="range" min="0" max="1000" value={along} oninput={(e) => moveAlong(Number(e.currentTarget.value))}
          aria-label="Move along the episodes" aria-valuetext={middle?.code} />
        <span class="note">{shown.at(-1)!.date ? formatMonth(shown.at(-1)!.date!.slice(0, 7)) : ""}</span>
      </span>
    {/if}
  </div>
  <div class="row" bind:this={strip} onscroll={readPosition}>
    {#each shown as ep (ep.id)}
      <button class="ep" style:width={cardWidths.get(ep.id) ? `${cardWidths.get(ep.id)}px` : null} data-episode={ep.id} aria-pressed={app.episode === ep.id} class:faded={!episodeVisible(ep, app.filters!)} title={ep.title} onclick={() => open(ep.id)}>
        <span class="code">{ep.code}<span>{formatDay(ep.date)}</span></span>
        <b class="serif">{ep.title}</b>
      </button>
    {:else}
      <p class="empty">No episode matches “{find.trim()}”.</p>
    {/each}
  </div>
</nav>

{#if current}
  {@const epLoaded = !!player.passageId && app.idx!.passage.get(player.passageId)?.episode_id === current.id}
  {@const epPlaying = epLoaded && !player.paused}
  <div class="reader" class:alone={!hasRelated} bind:this={reader}>
    <article class="read">
      <header class="lead">
        <p class="kicker"><span>{current.code}</span>{#if current.date}<span>{formatDay(current.date)}</span>{/if}{#if current.era}<span>{current.era}</span>{/if}{#if passages.length}<span>{plural(passages.length, "passage")}</span>{/if}</p>
        <h2 class="serif">{current.title}</h2>
        <div class="acts">
          <!-- The same play button as a passage's (app.css, .play), larger and filled as the page's main action. -->
          {#if current.audio_url}<button class="play big" class:on={epPlaying} aria-pressed={epPlaying} aria-label={epPlaying ? "Pause the episode" : "Listen to the episode"}
            onclick={() => (epPlaying ? player.pause() : epLoaded && !player.stopsAtEnd ? player.toggle() : app.listen(current.id))}>
            {#if epPlaying}<span class="eq" aria-hidden="true"><i></i><i></i><i></i><i></i></span>Playing{:else}Listen{/if}
          </button>{/if}
          <button class="linkish tomap" onclick={() => app.showOnly([current.id])}><MapMark size={20} />Show in the map</button>
        </div>
        {#if topEntities.length}
          <div class="about"><span class="label">Discusses most</span>
            <span class="topics">{#each topEntities as e (e.id)}<button class="topic" onclick={() => app.selectEntity(e.id)}><TypeMark type={e.type} />{e.label}</button>{/each}</span></div>
        {/if}
      </header>
      {#if !hasText}<p class="empty">The transcript text is not included in this archive.</p>{/if}
      {#each hasText ? passages : [] as p (p.id)}
        <!-- A click marks a passage too, which also reaches the last ones, that never get to the middle of the screen. -->
        <div class="psg" id="psg-{p.id}" class:reading={app.reading === p.id} class:current={readingNow === p.id} class:plain={!hasTimes && !current.audio_url} role="presentation" onclick={() => (readingNow = p.id)}>
          {#if hasTimes || current.audio_url}
            <div class="tc">
              {#if current.audio_url}<PlayButton id={p.id} start={p.start_s} title="Listen from here" />
              {:else if p.start_s !== null}<span class="time">{formatTime(p.start_s)}</span>{/if}
            </div>
          {/if}
          {#if p.text}
            {@const now = spoken?.pid === p.id ? spoken.w : -1}
            <!-- Words are only cut into pieces in the passage being played, the others stay plain text.
                 A name is a real link, so it wraps with the text and punctuation stays next to it. -->
            <p class:following={now >= 0}>{#each runs(p.text, mentionsIn.get(p.id) ?? [], now >= 0 ? words.get(p.id)! : []) as r}{#if r.id}<a class="inline" href="#/episodes/{current.id}?open={r.id}" onclick={(ev) => { ev.preventDefault(); app.selectEntity(r.id!); }}>{#each r.pieces as x}{#if x.w >= 0}<span class:now={x.w === now} class:ahead={x.w > now}>{x.text}</span>{:else}{x.text}{/if}{/each}</a>{:else}{#each r.pieces as x}{#if x.w >= 0}<span class="word" class:now={x.w === now} class:ahead={x.w > now} role="presentation" onclick={() => seekWord(p.id, x.w)}>{x.text}</span>{:else}{x.text}{/if}{/each}{/if}{/each}</p>
          {/if}
        </div>
      {/each}
    </article>
    {#if hasRelated}
    <aside class="side" class:quiet={!related.length}>
      <h3 class="heading">Said elsewhere{#if readingAt} <button class="n at" title="Go to this passage" onclick={() => document.getElementById(`psg-${readingNow}`)?.scrollIntoView({ block: "center", behavior: motion() })}>close to {readingAt}</button>{/if}</h3>
      {#each related as r (r.source + r.target)}
        {#if !r.shared_entity_ids.length}<p class="wording">Close in wording only: it names none of the same topics.</p>{/if}
        <Quote passageId={r.target} ranges={[]} radius={90} />
      {:else}
        <p class="empty">Nothing close to this part in the other episodes.</p>
      {/each}
    </aside>
    {/if}
  </div>
{/if}
</div>

<style>
  /* The strip stays at the top while reading, so another episode is always one click away. */
  .strip { position: sticky; top: -8px; z-index: 6; background: var(--bg); padding-block: 6px 0; display: flex; flex-direction: column; gap: 10px; border-bottom: 1px solid var(--line); }
  .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 16px; }
  .find { flex: 0 1 300px; min-width: 0; }
  .count { white-space: nowrap; font-variant-numeric: tabular-nums; }
  .scrub { flex: 1 1 280px; display: flex; align-items: center; gap: 12px; min-width: 0; }
  .scrub .note { white-space: nowrap; font-family: var(--font-data); font-size: 11.5px; }
  /* A thin line with a small handle: a minor control, drawn as one. */
  .scrub input { flex: 1; min-width: 0; appearance: none; -webkit-appearance: none; height: 18px; background: none; cursor: pointer; }
  .scrub input::-webkit-slider-runnable-track { height: 2px; background: var(--line); border-radius: 2px; }
  .scrub input::-moz-range-track { height: 2px; background: var(--line); border-radius: 2px; }
  .scrub input::-webkit-slider-thumb { -webkit-appearance: none; width: 12px; height: 12px; margin-top: -5px; border-radius: 50%; background: var(--ink); border: 2px solid var(--bg); box-shadow: 0 0 0 1px var(--ink-3); }
  .scrub input::-moz-range-thumb { width: 10px; height: 10px; border-radius: 50%; background: var(--ink); border: 2px solid var(--bg); }
  /* The episodes as a shelf: code and date, then the title, under a hairline that turns to ink for
     the open one. No frames; the row fades out at its edges, so nothing looks cut off. */
  .row { display: flex; gap: 22px; overflow-x: auto; scroll-snap-type: x proximity; scroll-padding-inline: 24px; scrollbar-width: none; padding: 0 24px 12px;
    mask-image: linear-gradient(to right, transparent, #000 24px, #000 calc(100% - 24px), transparent);
    -webkit-mask-image: linear-gradient(to right, transparent, #000 24px, #000 calc(100% - 24px), transparent); }
  .row::-webkit-scrollbar { display: none; }
  .ep { flex: none; width: 196px; padding: 10px 0 0; border: 0; border-top: 2px solid var(--line); background: none; cursor: pointer; text-align: left; display: flex; flex-direction: column; gap: 4px;
    scroll-snap-align: start; color: var(--ink-2); font: inherit; transition: border-color var(--quick), color var(--quick); }
  .ep:hover { border-top-color: var(--ink-3); color: var(--ink); }
  .ep[aria-pressed="true"] { border-top-color: var(--ink); color: var(--ink); }
  .ep.faded { opacity: 0.45; }
  .code { display: flex; gap: 10px; font-family: var(--font-data); font-size: 11px; color: var(--ink-3); white-space: nowrap; }
  .ep b { font-size: 14px; font-weight: 600; line-height: 1.3; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; min-height: 2.6em; }

  /* The reader spans the strip's width: the text takes all the room the side column leaves, and a
     wider screen sets it a little larger (17 to 20 px) with more leading, so long lines stay easy to
     follow. The side column ("Said elsewhere") grows with the screen from 300 to 460 px. */
  .reader { --read-size: clamp(17px, 11px + 0.5vw, 20px); --gutter: 96px;
    margin-top: 8px; display: grid; grid-template-columns: minmax(0, 1fr) clamp(300px, 24vw, 460px);
    gap: clamp(40px, 3.5vw, 72px); align-items: start; scroll-margin-top: calc(var(--strip-h) - 4px); padding-inline: 24px; }
  .reader.alone { grid-template-columns: minmax(0, 1fr); }
  .read { min-width: 0; padding-block: 28px 48px; }
  /* The episode's own title page: kicker, title, the one filled button, then what it is about. */
  .lead { margin-left: var(--gutter); display: flex; flex-direction: column; gap: 14px; padding-bottom: 26px; margin-bottom: 8px; border-bottom: 1px solid var(--line); }
  .kicker { margin: 0; display: flex; flex-wrap: wrap; gap: 4px 14px; font-family: var(--font-data); font-size: 11.5px; color: var(--ink-3); letter-spacing: 0.01em; }
  /* The title takes the whole column and breaks only when it does not fit, then into balanced lines. */
  h2 { font-size: clamp(28px, 2.4vw, 38px); line-height: 1.12; letter-spacing: -0.015em; margin: -4px 0 0; font-weight: 600; text-wrap: balance; }
  .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 20px; }
  .about { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0 14px; align-items: baseline; }
  .about .label { font-size: 12.5px; color: var(--ink-3); white-space: nowrap; }
  .time { font-family: var(--font-data); font-size: 12px; color: var(--ink-3); }
  /* A passage is text on the page; its time stands in the margin, and the passage being read is
     marked by a thin bar in that margin, which the side column repeats. */
  .psg { display: grid; grid-template-columns: var(--gutter) minmax(0, 1fr); padding-block: 12px; position: relative; }
  .psg.plain { grid-template-columns: minmax(0, 1fr); }
  .psg::before { content: ""; position: absolute; left: calc(var(--gutter) - 12px); top: 16px; bottom: 16px; width: 2px; border-radius: 2px; background: var(--accent); opacity: 0; transition: opacity var(--base) var(--ease); }
  .psg.current::before { opacity: 1; }
  /* The time stands right-aligned in the margin, with room between it and the passage marker. The
     pill keeps one width while it plays, so nothing moves when the triangle turns into bars. */
  .tc { padding-top: 3px; padding-right: 22px; justify-self: end; }
  .tc :global(.play) { min-width: 66px; }
  /* The play button is PlayButton.svelte; here it is quieter, and on the accent colour while it plays. */
  .tc :global(.play) { background: none; padding-inline: 4px 8px; color: var(--ink-3); }
  .tc :global(.play:hover), .psg.current .tc :global(.play) { color: var(--ink); }
  .tc :global(.play:hover), .tc :global(.play.on), .psg.current .tc :global(.play:hover), .psg.current .tc :global(.play.on) { background: var(--accent); color: var(--accent-ink); }
  .psg p { font-family: var(--font-read); font-size: var(--read-size); line-height: 1.75; margin: 0; }
  .inline { color: inherit; cursor: pointer; text-decoration: underline; text-decoration-color: color-mix(in srgb, var(--ink-3) 70%, transparent); text-decoration-thickness: 1px; text-underline-offset: 3px; }
  .inline:hover { background: var(--mark); }
  .side { position: sticky; top: calc(var(--strip-h) + 2px); max-height: calc(100vh - var(--strip-h) - 80px - var(--bottom-room, 0px)); overflow: auto; padding: 28px 0 14px 22px; border-left: 2px solid var(--accent); }
  .side.quiet { border-left-color: var(--line); }
  .side .heading { font-size: 17px; flex-wrap: wrap; }
  .at { border: 0; background: none; padding: 0; cursor: pointer; font-family: var(--font-data); font-size: 11.5px; color: var(--ink-3); }
  .at:hover { color: var(--ink); text-decoration: underline; text-underline-offset: 3px; }
  .side :global(.quote) { padding-block: 14px; }
  /* Below this the side column would leave the text too narrow: one column. */
  @media (max-width: 980px) { .reader { grid-template-columns: minmax(0, 1fr); } .side { display: none; } }
  /* On a low window the strip would take most of the screen, so it scrolls away. */
  @media (max-height: 620px) { .strip { position: static; } .reader { scroll-margin-top: 0; } .side { top: 0; } }
  @media (max-width: 620px) { .read { --gutter: 0px; } .psg { grid-template-columns: minmax(0, 1fr); gap: 4px; } .psg::before { left: -10px; } .reader { padding-inline: 4px; --gutter: 0px; } .tc { justify-self: start; padding-right: 0; } }
  /* The passage being played: words still to come are a little lighter, the spoken one is marked. */
  .following .ahead { color: var(--ink-2); }
  .following .now { background: var(--accent); color: var(--accent-ink); border-radius: 3px; box-shadow: 0 0 0 2px var(--accent); }
  .following .word { cursor: pointer; }
  .following .word:hover { text-decoration: underline; text-decoration-color: var(--ink-3); }
  .psg.reading { background: color-mix(in srgb, var(--mark) 45%, transparent); border-radius: 8px; box-shadow: 0 0 0 6px color-mix(in srgb, var(--mark) 45%, transparent); }
  .tomap { display: inline-flex; align-items: center; gap: 6px; }
  .wording { margin: 10px 0 -4px; font-size: 12px; color: var(--ink-3); }
</style>
