<script lang="ts">
  // The Philosophers' Table: a concept in the middle, the thinkers most discussed with it around it,
  // and the passages behind each place. Ranking and stances come from table.json (views/table.py);
  // this view arranges and draws them. A spoke's width is the passages naming both; it is solid in
  // the colour of a stated position, and a thin dashed line where they are only named together.
  import { scale, fade } from "svelte/transition";
  import { app } from "../../lib/state.svelte.ts";
  import type { PhilosophersTable, TableSeat } from "../../lib/discover/data.ts";
  import { arrange, lineWidth, placeAt, seatOf, STANCE, stanceCounts, stancesOf, tiesAmong } from "../../lib/discover/table.ts";
  import { label, life, open, portrait } from "../../lib/discover/names.ts";
  import { reducedMotion } from "../../lib/motion.ts";
  import Evidence from "./Evidence.svelte";
  import ViewHead from "./ViewHead.svelte";
  import Grip from "./Grip.svelte";
  import Picker from "./Picker.svelte";

  let { data }: { data: PhilosophersTable } = $props();
  const S = $derived(data.settings);
  const byId = $derived(new Map(data.concepts.map((c) => [c.id, c])));
  const concept = $derived(byId.get(app.lensFocus ?? "") ?? byId.get(data.default ?? "") ?? data.concepts[0]);

  // The free place and the thinker looked at belong to one table: a new concept clears them.
  let guestId = $state<string | null>(null);
  let chosen = $state<string | null>(null);
  let choosing = $state<"concept" | "guest" | null>(null);
  let lastConcept = "";
  $effect(() => { if (concept && concept.id !== lastConcept) { lastConcept = concept.id; guestId = null; chosen = null; choosing = null; } });

  const guest = $derived(guestId ? concept?.guests.find((g) => g.id === guestId) ?? null : null);
  const places = $derived(concept ? arrange(concept, S.seats, guest) : []);
  const seated = $derived(places.flatMap((p) => (p.kind === "thinker" ? [p.seat] : [])));
  const most = $derived(Math.max(1, ...seated.map((s) => s.passages)));
  const selected = $derived(chosen && concept ? seatOf(concept, chosen) ?? null : null);
  const counts = $derived(stanceCounts(concept?.seats ?? []));
  const ties = $derived(app.idx ? tiesAmong(seated.map((s) => s.id), app.idx.edgesOf, S.statuses, S.against ?? []) : []);
  const tiesOf = (id: string) => ties.filter((t) => t.a === id || t.b === id);

  // Geometry: the table fits the stage, the seats on a ring around it.
  let W = $state(900), H = $state(600);
  const size = $derived(Math.max(300, Math.min(W, H)));
  const cx = $derived(W / 2), cy = $derived(H / 2);
  const tableR = $derived(size * 0.22);
  const ringR = $derived(size * 0.37);
  const seatD = $derived(Math.round(Math.max(40, Math.min(70, size * 0.088))));
  const n = $derived(places.length);
  const at = (i: number) => { const p = placeAt(i, n); return { x: cx + ringR * p.x, y: cy + ringR * p.y, ux: p.x, uy: p.y }; };
  const indexOf = (id: string) => places.findIndex((p) => p.kind === "thinker" && p.seat.id === id);
  // A chord between two seats bends toward the middle, under the table's rim.
  function chord(a: string, b: string) {
    const p = at(indexOf(a)), q = at(indexOf(b));
    return `M${p.x},${p.y} Q${cx + (p.x + q.x - 2 * cx) * 0.18},${cy + (p.y + q.y - 2 * cy) * 0.18} ${q.x},${q.y}`;
  }
  const delay = (i: number) => (reducedMotion() ? 0 : 60 + i * 45);

  const conceptItems = $derived(data.concepts.map((c) => ({ id: c.id, label: label(c.id), note: `${c.passages}` })));
  const guestItems = $derived((concept?.guests ?? []).map((g) => ({ id: g.id, label: label(g.id), note: `${g.passages}`, img: portrait(g.id) })));
  let overlay = $state<HTMLElement | null>(null);
  // The search opens ready to type: focused, with what it holds selected, after the picker has set it.
  $effect(() => {
    if (!choosing || !overlay) return;
    const box = overlay.querySelector<HTMLInputElement>("input");
    const frame = requestAnimationFrame(() => { box?.focus(); box?.select(); });
    return () => cancelAnimationFrame(frame);
  });

  const stanceLine = (s: TableSeat) => `${STANCE[s.stance].label}`;
  const said = (s: TableSeat) => s.stated.map((r) => `${label(r.subject)} ${r.label} ${label(r.subject === s.id ? concept!.id : s.id)}`);
  const ariaSeat = (s: TableSeat) => `${label(s.id)}: ${STANCE[s.stance].label.toLowerCase()}, ${STANCE[s.stance].basis(S)}. ${s.passages} passages in ${s.episodes} episodes.`;
</script>

<!-- Escape closes the open choice first, then lets go of the thinker looked at. -->
<svelte:window onkeydown={(e) => { if (e.key !== "Escape") return; if (choosing) choosing = null; else chosen = null; }} />

<ViewHead title="The Philosophers' Table" claim="Positions as stated in the podcast, checked against the passage"
  summary="A concept at the centre and the thinkers most discussed with it around it, ranked by the passages that name both. A position is shown only where the podcast states one; being discussed together is not a position. Click the table to change the concept, a thinker for the passages.">
  {#snippet info()}
    <h4>Seats</h4><p>Up to {S.seats} thinkers, ranked by distinct passages that name both or state a relation between them. A thinker needs {S.min_shared_passages} such passages, or a stated relation. Only people linked to Wikidata with a known lifetime{S.exclude_living ? ", not living" : ""}. Fewer eligible thinkers leave seats empty; the last seat takes a guest of your choice.</p>
    <h4>Stance</h4><p>From relations the extraction found with the thinker as subject and the concept as object, verified against the passage ({S.statuses.join(", ").replaceAll("_", " ")}): {#each stancesOf(S).filter((st) => st !== "undetermined") as st, i}{i ? "; " : ""}{STANCE[st].label.toLowerCase()}: {STANCE[st].basis(S)}{/each}. Anything else is undetermined. Only a predicate that states a direction gives a supportive or critical stance; putting an idea forward or holding a view about it does not.</p>
    <h4>Evidence</h4><p>The passages of the stated relations first, then the passages that name both, nearest mentions first.</p>
  {/snippet}
</ViewHead>

<div class="lens-body">
  <!-- A click on the room around the table (not on a seat, the concept or a choice) lets go of the
       thinker looked at; the keyboard does the same with Escape. -->
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
  <div class="lens-stage stage" bind:clientWidth={W} bind:clientHeight={H}
    onclick={(e) => { if (!(e.target as Element).closest("button, .choose")) { chosen = null; choosing = null; } }}>
    {#if concept}
      <svg class="lens-svg" viewBox="0 0 {W} {H}" aria-hidden="true">
        <defs>
          <radialGradient id="top" cx="50%" cy="42%" r="62%">
            <stop offset="0%" stop-color="var(--surface)" /><stop offset="100%" stop-color="var(--surface-2)" />
          </radialGradient>
        </defs>
        {#key concept.id}
          <g class="spokes">
            {#each places as p, i}
              {#if p.kind === "thinker"}
                {@const a = at(i)}
                <line x1={cx + tableR * a.ux} y1={cy + tableR * a.uy} x2={a.x - (seatD / 2) * a.ux} y2={a.y - (seatD / 2) * a.uy}
                  class="spoke {p.seat.stance}" class:dim={selected && selected.id !== p.seat.id} class:on={selected?.id === p.seat.id}
                  style:--c={STANCE[p.seat.stance].token} style:--d="{delay(i)}ms"
                  stroke-width={p.seat.stance === "undetermined" ? 1.2 : lineWidth(p.seat.passages, most)} pathLength={p.seat.stance === "undetermined" ? undefined : 1} />
              {/if}
            {/each}
          </g>
        {/key}
        {#if selected && indexOf(selected.id) >= 0}
          {#each tiesOf(selected.id) as t (t.a + t.b + t.label)}
            <path d={chord(t.a, t.b)} class="tie" class:against={t.against} in:fade={{ duration: 250 }} />
          {/each}
        {/if}
        <circle cx={cx} cy={cy} r={tableR + 7} class="rim" />
        <circle cx={cx} cy={cy} r={tableR} fill="url(#top)" class="top" />
      </svg>

      <button class="centre" style:left="{cx}px" style:top="{cy}px" style:width="{tableR * 1.7}px" style:height="{tableR * 1.7}px"
        aria-label="Concept: {label(concept.id)}. Choose another concept" aria-expanded={choosing === "concept"} onclick={() => (choosing = choosing === "concept" ? null : "concept")}>
        {#key concept.id}
          <span class="what" in:scale={{ start: 0.92, duration: 450 }}>
            <small>Concept</small>
            <b style:font-size="{Math.max(17, Math.min(30, tableR / Math.max(5, label(concept.id).length) * 2.6))}px">{label(concept.id)}</b>
            <span class="lens-num">{concept.passages} passages · {concept.positions} of {concept.seats.length} stated</span>
          </span>
        {/key}
        <span class="change">Change</span>
      </button>

      {#each places as p, i (p.kind === "thinker" ? p.seat.id : `${p.kind}-${i}`)}
        {@const a = at(i)}
        {#if p.kind === "thinker"}
          {@const s = p.seat}
          <button class="seat {s.stance}" class:on={selected?.id === s.id} class:dim={selected && selected.id !== s.id} class:guest={p.guest}
            style:left="{a.x}px" style:top="{a.y}px" style:--d="{seatD}px" style:--c={STANCE[s.stance].token}
            aria-label={ariaSeat(s)} aria-pressed={selected?.id === s.id} onclick={() => (chosen = chosen === s.id ? null : s.id)}
            in:scale={{ start: 0.5, duration: 420, delay: delay(i) }} out:fade={{ duration: 160 }}>
            <span class="face">{#if portrait(s.id)}<img src={portrait(s.id)} alt="" loading="lazy" />{:else}<i>{label(s.id)[0]}</i>{/if}</span>
            <span class="tag"><b>{label(s.id)}</b><small><i></i>{stanceLine(s)} · <span class="lens-num">{s.passages}</span></small></span>
          </button>
          {#if p.guest}<button class="unseat" style:left="{a.x + seatD * 0.42}px" style:top="{a.y - seatD * 0.42}px" aria-label="Remove {label(s.id)} from the table"
            onclick={() => { guestId = null; if (chosen === s.id) chosen = null; }} in:scale={{ duration: 200 }}>×</button>{/if}
        {:else if p.kind === "empty"}
          <span class="seat empty" style:left="{a.x}px" style:top="{a.y}px" style:--d="{seatD}px" title="No further thinker is discussed often enough with {label(concept.id)}"
            in:fade={{ duration: 300, delay: delay(i) }}><span class="face"></span><span class="tag"><small>Empty</small></span></span>
        {:else}
          <button class="seat free" style:left="{a.x}px" style:top="{a.y}px" style:--d="{seatD}px" disabled={!guestItems.length}
            aria-label={guestItems.length ? `Invite a thinker to the free seat (${guestItems.length} more are discussed with ${label(concept.id)})` : "No other thinker is discussed with this concept"}
            onclick={() => (choosing = "guest")} in:fade={{ duration: 300, delay: delay(i) }}>
            <span class="face">+</span><span class="tag"><small>{guestItems.length ? "Invite" : "No guests"}</small></span>
          </button>
        {/if}
      {/each}

      {#if choosing}
        <!-- The choice: one card in the middle of the stage, over a veil that quiets the table. The
             search and its list live inside the card, which scrolls the list within its own height. -->
        <div class="veil" transition:fade={{ duration: 180 }} aria-hidden="true"></div>
        <div class="choose" bind:this={overlay} role="dialog" aria-modal="false" aria-labelledby="choose-title"
          transition:scale={{ start: 0.96, duration: 200 }}>
          <header>
            <div>
              <h3 id="choose-title">{choosing === "concept" ? "Choose a concept" : "Invite a thinker"}</h3>
              <p>{choosing === "concept" ? `The ${data.concepts.length} most discussed, by passages` : `Also discussed with ${label(concept.id)}, by passages naming both`}</p>
            </div>
            <button class="x" aria-label="Close" title="Close (Esc)" onclick={() => (choosing = null)}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
            </button>
          </header>
          {#if choosing === "concept"}
            <Picker inline items={conceptItems} value={concept.id} placeholder="Search concepts" big color="var(--hue-2)"
              onpick={(id) => { choosing = null; app.lensFocus = id; }} />
          {:else}
            <Picker inline items={guestItems} value={null} placeholder="Search thinkers" big
              onpick={(id) => { choosing = null; guestId = id; chosen = id; }} />
          {/if}
        </div>
      {/if}
    {/if}
  </div>
  <Grip name="table" />
  <aside class="lens-side" aria-live="polite">
    {#if concept}
      {#key selected?.id ?? concept.id}
        <div class="side" in:fade={{ duration: 220 }}>
          {#if selected}
            {@const s = selected}
            <button class="btn quiet back" onclick={() => (chosen = null)}>← {label(concept.id)}</button>
            <div class="who">
              {#if portrait(s.id)}<img src={portrait(s.id)} alt="" />{/if}
              <div><h2><button class="name" onclick={() => open(s.id)}>{label(s.id)}</button></h2><p class="sub">{life(s.id)}</p></div>
            </div>
            <p class="stance" style:--c={STANCE[s.stance].token}><i class="mark {s.stance}"></i><b>{STANCE[s.stance].label}</b><span>{STANCE[s.stance].basis(S)}</span></p>
            <p class="figs"><span class="lens-num">{s.passages}</span> passages naming both, in <span class="lens-num">{s.episodes}</span> episodes</p>

            <h3>Stated in the podcast</h3>
            {#if s.stated.length}
              {#each s.stated as r, k (r.predicate + r.subject)}
                <p class="rel">{said(s)[k]}</p>
                <Evidence passages={r.evidence} mark={[s.id, concept.id]} first={1} />
              {/each}
            {:else}
              <p class="empty">No stated relation. The podcast names them together, but no position could be read from it: insufficient evidence for a stance.</p>
            {/if}

            {#if s.evidence.length}
              <h3>Named together <span class="lens-num">{s.passages - new Set(s.stated.flatMap((r) => r.evidence)).size}</span></h3>
              <Evidence passages={s.evidence} mark={[s.id, concept.id]} first={2} />
            {/if}

            {#if tiesOf(s.id).length}
              <h3>With others at this table</h3>
              {#each tiesOf(s.id) as t}
                {@const other = t.a === s.id ? t.b : t.a}
                <button class="lens-row" onclick={() => (chosen = other)}>
                  <span class:against={t.against}>{t.a === s.id ? `${t.label} ${label(other)}` : `${label(other)} ${t.label} ${label(s.id)}`}</span><small>{t.evidence.length}</small>
                </button>
              {/each}
            {/if}
          {:else}
            <h2><button class="name" onclick={() => open(concept.id)}>{label(concept.id)}</button></h2>
            <p class="sub"><span class="lens-num">{concept.passages}</span> passages · <span class="lens-num">{concept.candidates}</span> thinkers discussed with it</p>
            {#each stancesOf(S) as st}
              {@const at_table = concept.seats.filter((x) => x.stance === st)}
              {#if at_table.length}
                <h3><i class="mark {st}" style:--c={STANCE[st].token}></i>{STANCE[st].label} <span class="lens-num">{at_table.length}</span></h3>
                {#each at_table as x (x.id)}
                  <button class="lens-row" onclick={() => (chosen = x.id)}>{label(x.id)}<small>{x.passages}</small></button>
                {/each}
              {/if}
            {/each}
            <p class="note">A stance comes only from a relation stated in the podcast and checked against its passage. Being named together is never counted as one.</p>
          {/if}
        </div>
      {/key}
    {/if}
  </aside>
</div>

<div class="lens-caption">
  {#each stancesOf(S) as st}
    <span class="key"><i class="mark {st}" style:--c={STANCE[st].token}></i>{STANCE[st].label}{#if concept}<b>{counts.get(st)}</b>{/if}</span>
  {/each}
  <span class="key"><svg width="26" height="10" aria-hidden="true"><path d="M1 5H25" stroke="var(--ink-2)" stroke-width="3" /></svg>stated position</span>
  <span class="key"><svg width="26" height="10" aria-hidden="true"><path d="M1 5H25" stroke="var(--ink-3)" stroke-width="1.2" stroke-dasharray="3 3" /></svg>named together only</span>
  {#if concept}
    <span class="figs"><span><b>{concept.seats.length}</b> of <b>{S.seats}</b> seats filled</span><span>ranked by passages naming both</span></span>
  {/if}
</div>

<style>
  .stage { container-type: size; }
  /* The table: a disc a shade lighter than the room, its rim a hairline. */
  .top { stroke: var(--line); stroke-width: 1; filter: drop-shadow(0 10px 28px rgb(0 0 0 / 0.12)); }
  .rim { fill: none; stroke: color-mix(in srgb, var(--ink) 8%, transparent); stroke-width: 1; }
  /* Spokes draw out from the table when a concept is set. */
  .spoke { stroke: var(--c); stroke-linecap: round; opacity: 0.7; stroke-dasharray: 1; stroke-dashoffset: 1;
    animation: draw 0.7s var(--ease) var(--d) forwards; transition: opacity var(--quick); }
  .spoke.undetermined { stroke: var(--ink-3); opacity: 0.45; animation: appear 0.5s var(--ease) var(--d) forwards; stroke-dasharray: 3 4; stroke-dashoffset: 0; }
  .spoke.dim { opacity: 0.15; }
  .spoke.on { opacity: 1; }
  @keyframes draw { to { stroke-dashoffset: 0; } }
  @keyframes appear { from { opacity: 0; } }
  .tie { fill: none; stroke: var(--ink-2); stroke-width: 1.4; opacity: 0.6; }
  .tie.against { stroke: var(--hue-2); stroke-dasharray: 5 4; opacity: 0.85; }

  /* The concept on the table: the serif, large, the way to change it said quietly under it. */
  .centre { position: absolute; transform: translate(-50%, -50%); border: 0; border-radius: 50%; background: none; color: var(--ink); cursor: pointer;
    display: grid; place-items: center; padding: 0; font: inherit; }
  .centre .what { display: grid; justify-items: center; gap: 4px; max-width: 100%; text-align: center; }
  .centre small { font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.1em; color: var(--ink-3); }
  .centre b { font-family: var(--font-read); font-weight: 600; line-height: 1.1; text-wrap: balance; overflow-wrap: anywhere; }
  .centre .what > span { font-size: 11.5px; color: var(--ink-3); }
  .centre .change { position: absolute; bottom: 14%; font-size: 11.5px; color: var(--ink-3); opacity: 0; transform: translateY(3px); transition: opacity var(--quick), transform var(--quick); }
  .centre:hover .change, .centre:focus-visible .change, .centre[aria-expanded="true"] .change { opacity: 1; transform: none; }
  .centre:focus-visible { outline: 2px solid var(--hue-1); outline-offset: 6px; }

  /* A seat: the portrait in a ring of its stance, the name and stance on a small glass tag under it.
     Mixed is ringed half in each of the two colours; undetermined with a dashed grey ring. */
  .seat { position: absolute; transform: translate(-50%, calc(var(--d) / -2)); display: grid; justify-items: center; gap: 4px; border: 0; background: none; padding: 0;
    color: var(--ink); font: inherit; cursor: pointer; width: calc(var(--d) * 2.3);
    transition: left var(--slow) var(--ease), top var(--slow) var(--ease), opacity var(--quick); }
  .face { width: var(--d); height: var(--d); border-radius: 50%; display: grid; place-items: center; overflow: hidden; background: var(--surface-2);
    box-shadow: 0 0 0 3px var(--c, var(--line)), 0 0 0 5px var(--bg), var(--shadow-s); transition: transform var(--quick) var(--spring), box-shadow var(--quick); }
  .face img { width: 100%; height: 100%; object-fit: cover; object-position: top; }
  .face i { font-style: normal; font-weight: 600; font-size: calc(var(--d) * 0.4); color: var(--ink-2); }
  .seat.mixed .face { box-shadow: 0 0 0 5px var(--bg), var(--shadow-s); outline: 3px solid transparent;
    background-image: linear-gradient(var(--surface-2), var(--surface-2)), conic-gradient(var(--hue-3) 0 50%, var(--hue-2) 50% 100%);
    background-origin: border-box; background-clip: padding-box, border-box; border: 3px solid transparent; }
  .seat.undetermined .face { box-shadow: 0 0 0 5px var(--bg), var(--shadow-s); outline: 2px dashed var(--ink-3); outline-offset: 1px; }
  .tag { display: grid; justify-items: center; max-width: 100%; padding: 2px 8px 3px; border-radius: 8px; background: var(--glass);
    backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px); }
  .tag b { font-size: 12.5px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; }
  .tag small { display: inline-flex; align-items: center; gap: 5px; font-size: 11px; color: var(--ink-3); white-space: nowrap; }
  .tag small i { width: 6px; height: 6px; border-radius: 50%; background: var(--c); }
  .seat.undetermined .tag small i { background: none; box-shadow: inset 0 0 0 1.2px var(--ink-3); }
  .seat:hover .face { transform: scale(1.06); }
  .seat.on .face { transform: scale(1.14); box-shadow: 0 0 0 3px var(--c, var(--line)), 0 0 0 6px var(--bg), 0 0 0 7px var(--c, var(--line)), var(--shadow); }
  .seat.mixed.on .face, .seat.undetermined.on .face { box-shadow: 0 0 0 6px var(--bg), 0 0 0 7px var(--ink-2), var(--shadow); }
  .seat.dim { opacity: 0.45; }
  .seat:focus-visible { outline: none; }
  .seat:focus-visible .face { box-shadow: 0 0 0 3px var(--c, var(--line)), 0 0 0 6px var(--bg), 0 0 0 8px var(--hue-1); }
  .seat.guest .tag { box-shadow: inset 0 0 0 1px var(--line); }
  .seat.empty { cursor: default; }
  .seat.empty .face { background: none; box-shadow: none; outline: 1.5px dashed var(--line); outline-offset: -1px; }
  .seat.free .face { background: none; box-shadow: none; outline: 1.5px dashed var(--ink-3); outline-offset: -1px; font-size: 22px; color: var(--ink-3); transition: outline-color var(--quick), color var(--quick), transform var(--quick) var(--spring); }
  .seat.free:hover:not(:disabled) .face { color: var(--hue-1); outline-color: var(--hue-1); }
  .seat.free:disabled { cursor: default; opacity: 0.55; }
  .seat.empty .tag, .seat.free .tag { background: none; backdrop-filter: none; }
  .unseat { position: absolute; transform: translate(-50%, -50%); width: 20px; height: 20px; border-radius: 50%; border: 1px solid var(--line); background: var(--surface);
    color: var(--ink-2); font-size: 13px; line-height: 1; display: grid; place-items: center; cursor: pointer; padding: 0; box-shadow: var(--shadow-s); }
  .unseat:hover { color: var(--ink); border-color: var(--ink-3); }

  /* Choosing a concept or a guest: a veil over the table and one card centred on the stage, never
     taller or wider than the stage; the list scrolls inside it. */
  .veil { position: absolute; inset: 0; z-index: 4; border-radius: inherit; background: color-mix(in srgb, var(--surface) 62%, transparent); backdrop-filter: blur(2px); }
  .choose { position: absolute; z-index: 5; left: 50%; top: 50%; translate: -50% -50%; box-sizing: border-box; width: min(380px, calc(100% - 32px)); height: min(480px, calc(100% - 32px));
    display: flex; flex-direction: column; gap: 12px; padding: 16px 14px 10px; border: 1px solid var(--line); border-radius: 18px; background: var(--surface); box-shadow: var(--shadow); }
  .choose header { display: flex; align-items: start; gap: 10px; padding: 0 2px; }
  .choose header > div { flex: 1; min-width: 0; }
  .choose h3 { margin: 0; font-family: var(--font-read); font-size: 17px; font-weight: 600; color: var(--ink); }
  .choose p { margin: 3px 0 0; font-size: 12px; color: var(--ink-3); }
  .choose .x { display: grid; place-items: center; width: 30px; height: 30px; margin: -4px -2px 0 0; border: 0; border-radius: 9px; background: none; color: var(--ink-3); cursor: pointer; flex: none; }
  .choose .x:hover { background: color-mix(in srgb, var(--ink) 7%, transparent); color: var(--ink); }

  /* The panel: who, their stance and its basis, then the passages. */
  .side { display: grid; grid-template-columns: minmax(0, 1fr); gap: 2px; min-width: 0; }
  .side > :global(*) { min-width: 0; }
  .back { justify-self: start; margin: -4px 0 8px -8px; }
  .who { display: flex; gap: 12px; align-items: center; }
  .who img { width: 56px; height: 56px; border-radius: 50%; object-fit: cover; object-position: top; flex: none; }
  .name { border: 0; background: none; padding: 0; font: inherit; color: inherit; cursor: pointer; text-align: left; text-decoration: underline; text-decoration-color: var(--line); text-underline-offset: 4px; }
  .stance { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; margin: 12px 0 0; padding: 8px 10px; border-radius: 10px;
    background: color-mix(in srgb, var(--c) 12%, transparent); font-size: 13px; }
  .stance b { font-weight: 600; }
  .stance span { color: var(--ink-2); }
  .figs { margin: 8px 0 0; font-size: 12.5px; color: var(--ink-3); }
  .rel { margin: 8px 0 4px; font-family: var(--font-read); font-style: italic; font-size: 14px; color: var(--ink); }
  .lens-side h3 { display: flex; align-items: center; gap: 7px; }
  .lens-side h3 .lens-num { margin-left: auto; font-weight: 400; }
  .against { color: var(--hue-2); }
  .note { margin: 16px 0 0; font-size: 12px; line-height: 1.45; color: var(--ink-3); }
  /* The stance mark, the same in the legend, the panel and the headings. */
  .mark { width: 10px; height: 10px; border-radius: 50%; flex: none; background: var(--c); display: inline-block; }
  .mark.mixed { background: conic-gradient(var(--hue-3) 0 50%, var(--hue-2) 50% 100%); }
  .mark.undetermined { background: none; box-shadow: inset 0 0 0 1.5px var(--ink-3); border: 0; outline: 1px dashed transparent; }

  @container (max-height: 520px) { .tag small { display: none; } }
  @media (prefers-reduced-motion: reduce) { .spoke { animation: none; stroke-dashoffset: 0; } .seat { transition: none; } }
</style>
