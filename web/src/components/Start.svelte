<script lang="ts">
  // The first page: a search field, one way into the map, and what the archive holds most of. The
  // whole map stays one click away instead of being the first thing shown; episodes and the
  // timeline are in the header.
  import { app } from "../lib/state.svelte.ts";
  import { reducedMotion } from "../lib/motion.ts";
  import { allTypes, typeStyle, typeVar } from "../lib/entityStyle.ts";
  import { lifeLabel, plural } from "../lib/format.ts";
  import { mostDiscussed, suggestions, type Suggestion } from "../lib/search.ts";
  import { enterMap, sky } from "../lib/sky.svelte.ts";
  import Search from "./Search.svelte";
  import TypeMark from "./TypeMark.svelte";
  import MapMark from "./MapMark.svelte";

  const ds = $derived(app.ds!);
  const lead = $derived(ds.site.lifespan_type ? typeStyle(ds.site.lifespan_type) : null);
  const people = $derived(lead ? mostDiscussed(ds, lead.type, 8) : []);
  // The first default type that is not people, usually concepts.
  const ideaType = $derived(allTypes().find((t) => t.type !== lead?.type && t.visibleByDefault) ?? null);
  const ideas = $derived(ideaType ? mostDiscussed(ds, ideaType.type, 10) : []);
  // Every other default type gets a short list further down.
  const otherTypes = $derived(allTypes().filter((t) => t.visibleByDefault && t.type !== lead?.type && t.type !== ideaType?.type));
  const examples = $derived(suggestions(ds));
  const eras = $derived([...new Set(ds.episodes.map((e) => e.era ?? "Unknown"))].sort());

  // What the sky behind lights up: topics matching the typed text, or the card pointed at.
  // The sky itself lies under every page (App.svelte), so it can turn into the map.
  const lit = $derived(sky.lit);
  $effect(() => () => { sky.lit = []; sky.pointed = null; sky.beckon = false; });

  // While the search list is open it is the one thing in front: the rest of the page steps back.
  let searching = $state(false);

  // Every way into the map on this page, the entrance, a card, a topic, a question, takes the same
  // passage (enterMap, Genesis.svelte) and arrives at what it asked for. The sky behind is the map:
  // pointed at, it leans closer (Constellation). The pressed look is set on the element itself
  // (enterMap): the page is leaving from that moment on, and a leaving page is not updated any more.
  const into = (go: () => void) => (ev: MouseEvent) => enterMap(go, ev.currentTarget as Element);

  const reduce = reducedMotion();

  // Passages per episode, in order of publication, for the small bars on a card.
  const byDate = $derived(ds.episodes.slice().sort((a, b) => (a.date ?? "").localeCompare(b.date ?? "")));
  function perEpisode(id: string): number[] {
    const counts = new Map<string, number>();
    for (const o of app.idx!.entity.get(id)!.occurrences) {
      const ep = app.idx!.passage.get(o.passage_id)?.episode_id;
      if (ep) counts.set(ep, (counts.get(ep) ?? 0) + 1);
    }
    return byDate.map((ep) => counts.get(ep.id) ?? 0);
  }

  // A card leans towards the pointer, as if it were a small object on the desk.
  function tilt(ev: PointerEvent) {
    if (reduce) return;
    const card = ev.currentTarget as HTMLElement, r = card.getBoundingClientRect();
    const x = (ev.clientX - r.left) / r.width, y = (ev.clientY - r.top) / r.height;
    card.style.transform = `perspective(700px) rotateX(${(0.5 - y) * 14}deg) rotateY(${(x - 0.5) * 16}deg) translateZ(4px)`;
    card.style.setProperty("--mx", `${x * 100}%`);
    card.style.setProperty("--my", `${y * 100}%`);
  }
  function untilt(ev: PointerEvent) { (ev.currentTarget as HTMLElement).style.transform = ""; sky.pointed = null; }

  // Numbers count up once when the page opens.
  function countUp(node: HTMLElement, to: number) {
    if (reduce) { node.textContent = to.toLocaleString("en"); return; }
    const start = performance.now();
    let raf = 0;
    const step = (now: number) => {
      const p = Math.min(1, (now - start) / 1300);
      node.textContent = Math.round(to * (1 - (1 - p) ** 3)).toLocaleString("en");
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return { destroy: () => cancelAnimationFrame(raf) };
  }

  // Each question starts from the default filters, so an earlier window can't hide its answer.
  function ask(s: Suggestion) {
    app.resetFilters();
    app.path = null;
    if (s.kind === "period") {
      // The whole map with a lifespan window draws exactly the people of that period.
      app.setFilters({ lived: [s.preset.start, s.preset.end], livedMatch: "within" });
      app.wholeMap();
    } else app.openEntity(s.entity.id);
  }
</script>

<div class="start">
  <section class="hero">
    <p class="kicker rise" style="--i:0">The spoken record of {plural(ds.summary.episodes, "episode")}</p>
    <h1 class="serif rise" style="--i:1">Who or what do you want to <em>explore</em>?</h1>
    <p class="lede rise" style="--i:2">Search everything said in {ds.site.title}, then read it, listen to it and follow how it connects.</p>
    <p class="stats rise" style="--i:3">
      <span><b use:countUp={app.topicCount}>0</b> topics</span>
      <span><b use:countUp={app.allLinks.length}>0</b> connections</span>
      <span><b use:countUp={ds.summary.passages}>0</b> passages</span>
    </p>
    <div class="ask rise" style="--i:4"><Search large onlight={(ids) => (sky.lit = ids)} onshown={(on) => (searching = on)} /></div>
    <p class="hint rise" class:receded={searching} style="--i:5">{lit.length ? `${plural(lit.length, "topic")} light up behind the field` : "Start typing a name, and watch the map behind light up."}</p>
    <div class="threshold rise" style="--i:6">
      <button class="door lit" class:receded={searching} class:at-rest={searching} onclick={into(() => app.wholeMap())}
        onpointerenter={() => (sky.beckon = true)} onpointerleave={() => (sky.beckon = false)}
        onfocus={() => (sky.beckon = true)} onblur={() => (sky.beckon = false)}>
        <MapMark idle />
        <span class="word">Explore the whole map</span>
        <span class="halo" aria-hidden="true"><span></span></span>
      </button>
    </div>
  </section>

  <div class="below" class:receded={searching}>
  {#if people.length}
    <section class="rise" style="--i:7">
      <h2 class="section-title">Most discussed {lead!.plural}</h2>
      <div class="people">
        {#each people as e, i (e.id)}
          {@const bars = perEpisode(e.id)}
          {@const most = Math.max(1, ...bars)}
          <button class="person" style:--c={typeVar(e.type)} style:--i={i}
            onpointermove={tilt} onpointerenter={() => (sky.pointed = e.id)} onpointerleave={untilt}
            onclick={into(() => app.openEntity(e.id))}>
            {#if e.image}<img src={e.image.thumb} alt="" loading="lazy" />
            {:else}<span class="initial" style:background={typeVar(e.type)}>{e.label[0]}</span>{/if}
            <b>{e.label}</b>
            <small>{lifeLabel(e.life) ?? plural(e.episode_ids.length, "episode")}</small>
            {#if bars.length > 1}
              <span class="spark" aria-hidden="true">{#each bars as n}<i class:none={!n} style:height="{n ? 3 + (n / most) * 11 : 2}px"></i>{/each}</span>
            {/if}
          </button>
        {/each}
      </div>
    </section>
  {/if}

  {#if ideas.length}
    <section class="rise" style="--i:8">
      <h2 class="section-title">Most discussed {ideaType!.plural}</h2>
      <div class="chips">
        {#each ideas as e (e.id)}
          <button class="chip big" onpointerenter={() => (sky.pointed = e.id)} onpointerleave={() => (sky.pointed = null)} onclick={into(() => app.openEntity(e.id))}><TypeMark type={e.type} />{e.label}</button>
        {/each}
      </div>
    </section>
  {/if}

  {#if examples.length}
    <section class="rise" style="--i:9">
      <h2 class="section-title">Or start from a question</h2>
      <div class="questions">
        {#each examples as s (s.text)}
          <button class="serif" onclick={into(() => ask(s))}>{s.text}</button>
        {/each}
      </div>
    </section>
  {/if}

  {#if otherTypes.length}
    <div class="lists">
      {#each otherTypes as t (t.type)}
        {@const rows = mostDiscussed(ds, t.type, 6)}
        {@const most = Math.max(1, ...rows.map((e) => e.mention_count))}
        <section>
          <h2 class="section-title">Most discussed {t.plural}</h2>
          <div class="toplist">
            {#each rows as e (e.id)}
              <button title={e.label} onclick={into(() => app.openEntity(e.id))}>{e.label}</button>
              <span class="track"><i style:width="{(e.mention_count / most) * 100}%" style:background={typeVar(t.type)}></i></span>
            {/each}
          </div>
        </section>
      {/each}
    </div>
  {/if}

  {#if eras.length > 1 && ds.site.era_label}
    <section>
      <h2 class="section-title">Episodes per {ds.site.era_label.toLowerCase()}</h2>
      <div class="toplist">
        {#each eras as era}
          {@const n = ds.episodes.filter((e) => (e.era ?? "Unknown") === era).length}
          <span>{era}</span><span class="track"><i style:width="{(n / ds.episodes.length) * 100}%" style:background="var(--accent)"></i></span>
        {/each}
      </div>
    </section>
  {/if}
  </div>
</div>

<style>
  .start { position: relative; max-width: 1010px; margin: 0 auto; padding-block: clamp(16px, 7vh, 80px) 40px; display: flex; flex-direction: column; gap: 28px; }
  .hero { display: flex; flex-direction: column; align-items: center; text-align: center; gap: 12px; }
  .kicker { margin: 0; font-size: 11.5px; letter-spacing: 0.14em; text-transform: uppercase; color: var(--ink-3); font-weight: 500; }
  h1 { font-size: clamp(32px, 5vw, 52px); line-height: 1.08; font-weight: 600; margin: 0; letter-spacing: -0.02em; text-wrap: balance; }
  h1 em { font-style: italic; padding-right: 0.06em; background: linear-gradient(100deg, var(--hue-1), var(--hue-2) 60%, var(--hue-3));
    -webkit-background-clip: text; background-clip: text; color: transparent; }
  .lede { margin: 0; color: var(--ink-2); font-size: 16px; max-width: 56ch; text-wrap: balance; }
  .stats { display: flex; gap: 22px; margin: 0; color: var(--ink-3); font: 12px var(--font-data); }
  .stats b { color: var(--ink); font-weight: 400; font-size: 14px; font-variant-numeric: tabular-nums; }
  /* Layers, back to front: the sky (fixed, under every page), the page, and the search field with its
     list. Each block of the page enters with an animation that keeps a transform, and so makes its
     own stacking context; later blocks would paint over the field's list whatever its z-index.
     The opening block is therefore lifted above the rest of the page, and the field (.ask; .field is the filter control in app.css) above its own
     neighbours, so the list lies in front of everything that follows. */
  .hero { position: relative; z-index: 2; }
  .ask { position: relative; z-index: 1; width: min(640px, 100%); margin-top: 6px; }
  .below { display: flex; flex-direction: column; gap: 28px; transition: opacity var(--base) var(--ease), filter var(--base) var(--ease); }
  .below.receded { opacity: 0.35; filter: saturate(0.6); }
  .ask :global(.search.large) { transition: transform var(--slow) var(--ease); }
  .ask :global(.search.large:focus-within) { transform: translateY(-1px); }
  .hint { margin: 0; min-height: 1.4em; color: var(--ink-3); font-size: 12.5px; transition: opacity var(--quick); }
  .hint.receded { opacity: 0; }
  section .section-title { margin-top: 0; text-align: center; }
  /* The way into the map: a line of type on a soft pill, with the light of .lit around it, and the map's mark in front of it (MapMark:
     its spark at rest, its passing stars when pointed at). Pointed at, a line in the colours of the
     heading is drawn under the words; pressed, the mark opens towards the viewer. */
  .threshold { margin-top: 10px; }
  /* The light travelling around it is the shared .lit (app.css), as on the Feedback button. */
  .door { --lit-r: 999px; display: inline-flex; align-items: center; gap: 12px; padding: 9px 22px 9px 16px; border: 1px solid transparent; border-radius: 999px;
    background: color-mix(in srgb, var(--surface) 55%, transparent); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
    color: var(--ink); font: inherit; cursor: pointer;
    transition: border-color var(--base) var(--ease), background-color var(--base) var(--ease), opacity var(--base) var(--ease), transform var(--quick) var(--ease); }
  .door:hover, .door:focus-visible { background: color-mix(in srgb, var(--surface) 80%, transparent); }
  .door:active { transform: scale(0.98); }
  .door.receded { opacity: 0.35; }
  .word { position: relative; font-family: var(--font-read); font-size: 19px; font-weight: 600; letter-spacing: -0.005em; }
  .word::after { content: ""; position: absolute; left: 0; right: 0; bottom: -3px; height: 1.5px; border-radius: 1px; transform: scaleX(0.18); transform-origin: left;
    background: linear-gradient(90deg, var(--hue-1), var(--hue-2) 60%, var(--hue-3)); transition: transform var(--slow) var(--ease); }
  .door:hover .word::after, .door:focus-visible .word::after, .door:global(.going) .word::after { transform: scaleX(1); }

  .people { display: flex; flex-wrap: wrap; justify-content: center; gap: 12px; }
  .person { --mx: 50%; --my: 50%; position: relative; overflow: hidden; width: 112px; display: flex; flex-direction: column; align-items: center; gap: 5px;
    padding: 14px 8px 12px; border: 1px solid var(--line); background: var(--glass); backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
    border-radius: 16px; cursor: pointer; color: inherit; font: inherit; text-align: center;
    transition: transform var(--slow) var(--ease), box-shadow var(--slow) var(--ease), border-color var(--quick); }
  .person::after { content: ""; position: absolute; inset: 0; pointer-events: none; opacity: 0; transition: opacity 0.3s;
    background: radial-gradient(150px circle at var(--mx) var(--my), color-mix(in srgb, var(--c) 22%, transparent), transparent 70%); }
  .person:hover { box-shadow: var(--shadow); border-color: color-mix(in srgb, var(--c) 40%, var(--line)); }
  .person:hover::after { opacity: 1; }
  .person img, .initial { width: 60px; height: 60px; border-radius: 50%; box-shadow: 0 0 0 3px var(--surface), 0 0 0 4.5px var(--c); }
  .person img { object-fit: cover; object-position: top; background: var(--surface-2); }
  .initial { display: grid; place-items: center; color: #fff; font-size: 24px; font-weight: 600; }
  .person b { margin-top: 6px; font-weight: 600; font-size: 13px; line-height: 1.25; }
  .person small { font-size: 11.5px; color: var(--ink-3); }
  .spark { display: flex; align-items: flex-end; gap: 1.5px; height: 14px; margin-top: 4px; }
  .spark i { width: 2.5px; border-radius: 1px; background: var(--c); opacity: 0.85; }
  .spark i.none { background: var(--line); opacity: 1; }
  .chips { justify-content: center; display: flex; }
  .big { padding: 5px 12px; font-size: 13.5px; background: var(--glass); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); }
  .questions { display: flex; flex-direction: column; max-width: 720px; margin: 0 auto; width: 100%; }
  .questions button { text-align: left; border: 0; border-top: 1px solid var(--line); background: none; padding: 10px 2px; cursor: pointer; color: inherit; font-size: 16px;
    transition: padding var(--quick) var(--ease), color var(--quick); }
  .questions button:hover { padding-left: 10px; color: var(--accent); }
  .lists { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 24px; }
  .toplist { display: grid; grid-template-columns: minmax(0, 1fr) 100px; gap: 6px 10px; align-items: center; font-size: 13.5px; }
  .toplist button { border: 0; background: none; text-align: left; padding: 0; cursor: pointer; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .toplist button:hover { text-decoration: underline; text-underline-offset: 3px; }
  .track { height: 6px; background: var(--surface-2); border-radius: 3px; overflow: hidden; }
  .track i { display: block; height: 100%; border-radius: 0 3px 3px 0; animation: grow 1s var(--ease) both; transform-origin: left; }
  @keyframes grow { from { transform: scaleX(0); } }
</style>
