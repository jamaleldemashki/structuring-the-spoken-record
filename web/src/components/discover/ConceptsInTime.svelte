<script lang="ts">
  import ViewControls from "../ViewControls.svelte";
  // Concepts in time: how much of each period's talk names a concept, period by period of history
  // (the time of the people discussed, not of the broadcast). One concept can be followed: its
  // company in each period, and whether its wording differs between two periods.
  import { untrack } from "svelte";
  import { app } from "../../lib/state.svelte.ts";
  import type { ConceptsInTime } from "../../lib/discover/data.ts";
  import { company, outcome, OUTCOME_LABEL, periodPeople, rowsOf, share, stats, streamPath } from "../../lib/discover/time.ts";
  import { label, open } from "../../lib/discover/names.ts";
  import { formatYear } from "../../lib/format.ts";
  import { hideTip, showTip } from "../../lib/discover/tip.svelte.ts";
  import Evidence from "./Evidence.svelte";
  import Info from "./Info.svelte";
  import ViewHead from "./ViewHead.svelte";
  import Grip from "./Grip.svelte";
  import Picker from "./Picker.svelte";

  let { data }: { data: ConceptsInTime } = $props();
  const MAX = 8;
  const rows = $derived(rowsOf(data));
  const P = $derived(data.periods);
  let from = $state(0), to = $state(0);
  $effect(() => { const n = data.periods.length; untrack(() => (to = n - 1)); });
  let area = $state(""), school = $state("");
  let lanes = $state(false);
  let period = $state<number | null>(null), other = $state<number | null>(null);
  let pointed = $state<string | null>(null);
  const C = $derived(data.concepts);
  const candidates = $derived(Object.keys(C).filter((c) => !area || C[c].area === area).sort((a, b) => C[b].dated_passages - C[a].dated_passages || a.localeCompare(b)));
  // The chosen concepts keep their colour while others come and go.
  let sel = $state<string[]>([]), slot = $state<Record<string, number>>({});
  function add(c: string) {
    if (sel.includes(c) || sel.length >= MAX) return;
    const used = new Set(sel.map((x) => slot[x]));
    slot[c] = [...Array(MAX).keys()].find((i) => !used.has(i))!;
    sel = [...sel, c];
  }
  function remove(c: string) { sel = sel.filter((x) => x !== c); if (app.lensFocus === c) app.lensFocus = null; }
  function defaults() { sel = []; slot = {}; candidates.filter((c) => area || C[c].area).slice(0, 5).forEach(add); }
  $effect(() => { void area; untrack(defaults); });
  const focus = $derived(app.lensFocus && C[app.lensFocus] ? app.lensFocus : null);
  $effect(() => { const f = focus; if (f) untrack(() => add(f)); });
  $effect(() => { void focus; period = null; other = null; });
  const color = (c: string) => `var(--s${(slot[c] ?? 0) + 1})`;

  const st = $derived(stats(data, rows, school));
  const K = $derived(P.map((_, k) => k).filter((k) => k >= from && k <= to));
  const few = $derived(data.settings.few_passages);
  const pct = (x: number) => (x >= 0.1 ? Math.round(x * 100) : +(x * 100).toFixed(1)) + "%";
  const whole = (x: number) => String(Math.round(x));
  const years = (k: number) => `${formatYear(Math.max(P[k].start, -800))} – ${P[k].end > 2000 ? "today" : formatYear(P[k].end)}`;
  const schools = $derived.by(() => {
    const n = new Map<string, number>();
    for (const r of rows) for (const s of r.schools) n.set(s, (n.get(s) ?? 0) + 1);
    return [...n].filter((x) => x[1] >= 3).sort((a, b) => b[1] - a[1]);
  });
  const areas = $derived([...new Set(Object.values(C).map((m) => m.area).filter((a): a is string => !!a))]);

  let W = $state(900), H = $state(540);
  const top = 56, bottom = 40, ml = 14, mr = 14;
  const bw = $derived((W - ml - mr) / Math.max(1, K.length));
  const half = $derived(bw * 0.26);
  const X = (i: number) => ml + bw * (i + 0.5);
  const streams = $derived.by(() => {
    const cs = sel.filter((c) => C[c]), plotH = H - top - bottom, xs = K.map((_, i) => X(i));
    if (!lanes) {
      const tot = K.map((k) => cs.reduce((s, c) => s + share(st, c, k), 0));
      const sy = (plotH * 0.94) / Math.max(0.05, ...tot), mid = top + plotH / 2;
      let acc = K.map((_, i) => mid - (tot[i] * sy) / 2);
      return cs.map((c) => {
        const y0 = acc, y1 = K.map((k, i) => y0[i] + share(st, c, k) * sy);
        acc = y1;
        const best = K.reduce((b, k, i) => (share(st, c, k) > share(st, c, K[b]) ? i : b), 0);
        return { c, d: streamPath(xs, y0, y1, half), lx: X(best), ly: (y0[best] + y1[best]) / 2 + 4, room: y1[best] - y0[best], value: share(st, c, K[best]), base: null as number | null, lane: 0 };
      });
    }
    const lh = plotH / Math.max(1, cs.length), max = Math.max(0.02, ...cs.flatMap((c) => K.map((k) => share(st, c, k)))), sy = (lh - 20) / max;
    return cs.map((c, j) => {
      const base = top + lh * (j + 1) - 4, y1 = K.map((k) => base - share(st, c, k) * sy);
      const best = K.reduce((b, k, i) => (share(st, c, k) > share(st, c, K[b]) ? i : b), 0);
      return { c, d: streamPath(xs, y1, K.map(() => base), half), lx: X(best), ly: y1[best] - 5, room: 99, value: share(st, c, K[best]), base, lane: base - lh + 20 };
    });
  });

  // Following one concept.
  const journey = $derived.by(() => {
    if (!focus) return null;
    const max = Math.max(0.02, ...K.map((k) => share(st, focus, k))), sh = Math.min(120, H * 0.22), base = 40 + sh, sy = (sh - 16) / max;
    const y1 = K.map((k) => base - share(st, focus, k) * sy);
    const people = K.map((k) => periodPeople(data, st, k, focus, 3));
    const room = Math.max(3, Math.floor((H - base - 150) / 26));
    const comp = K.map((k) => company(st, focus, k, room));
    const kept = new Set<string>();
    for (let i = 1; i < K.length; i++) for (const [o] of comp[i]) if (comp[i - 1].some(([p]) => p === o)) { kept.add(`${i - 1}|${o}`); kept.add(`${i}|${o}`); }
    return { base, y1, d: streamPath(K.map((_, i) => X(i)), y1, K.map(() => base), half), people, comp, kept, compTop: base + 30 + 3 * 15 + 22 };
  });
  const pair = $derived(period != null && other != null ? [Math.min(period, other), Math.max(period, other)] as const : null);
  const test = $derived(focus && pair ? C[focus].tests.find((t) => t.a === pair[0] && t.b === pair[1]) ?? null : null);
  const evidence = $derived(focus && period != null ? st.rows.filter((r) => r.w[period!] && r.cs.includes(focus)).sort((a, b) => b.w[period!] - a.w[period!]).map((r) => r.pid) : []);
  const publication = $derived.by(() => {
    if (!focus) return [];
    const n = new Map<string, number>();
    for (const o of app.idx!.entity.get(focus)?.occurrences ?? []) { const ep = app.idx!.passage.get(o.passage_id)?.episode_id; if (ep) n.set(ep, (n.get(ep) ?? 0) + 1); }
    return [...app.ds!.episodes].sort((a, b) => (a.date ?? "").localeCompare(b.date ?? "")).map((e) => ({ e, n: n.get(e.id) ?? 0 }));
  });
  function clickPeriod(k: number) {
    if (!focus) { period = period === k ? null : k; return; }
    if (period === k) { period = other; other = null; } else if (other === k) other = null; else if (period == null) period = k; else other = k;
  }
  const cut = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
</script>

<ViewHead title="Concepts through time" dot="var(--hue-2)" claim="Counted from names; periods from lifetimes"
  summary="How strongly each concept figures in what the podcast says about each period of history. A stream's thickness is the share of a period's passages that name the concept, so periods the podcast covers more do not look bigger. History here is the time of the people discussed, placed by when they lived, not when an episode came out. Click a stream to follow one concept.">
  {#snippet info()}
    <h4>Time</h4><p>The time of the material, not of the broadcast: a passage is placed by the people with known dates it names, at the middle of their lives, its weight shared when they fall in different periods. {data.undated} passages name no dated person and are left out.</p>
    <h4>Thickness</h4><p>The share of a period's placed passages that name the concept, so periods the podcast covers more do not look bigger. Each period is one measurement; curves only join them. Periods with fewer than {few} passages are marked.</p>
    <h4>Wording</h4><p>Sentences naming the concept in two periods, compared by the distance of their mean vectors (MPNet): a permutation test ({data.settings.permutations} splits{data.settings.permutation_unit === "episode" ? ", moving the sentences of an episode together, since they are not independent" : ""}) and a control with sentences about other concepts from the same periods ({data.settings.controls} draws). At least {data.settings.min_sentences} sentences per period.{data.settings.adjustment ? ` Each p is adjusted for the ${data.settings.tests} tests of this view (q, Benjamini-Hochberg), and a pair counts as different at q below 0.05.` : ""} A difference in wording is not by itself a difference in meaning.</p>
  {/snippet}
  {#if focus}<button class="btn quiet" onclick={() => (app.lensFocus = null)}>← All concepts</button>{/if}
  <!-- The concepts drawn, each a token in its stream's colour, and the field that adds one. -->
  <span class="chips">
    {#each sel as c (c)}
      <span class="tok" class:on={focus === c} style:--c={color(c)}><i></i><button class="go" onclick={() => (app.lensFocus = c)}>{label(c)}</button><button class="x" aria-label="Remove {label(c)}" title="Remove {label(c)}" onclick={() => remove(c)}>×</button></span>
    {/each}
    {#if sel.length < MAX}<Picker items={candidates.filter((c) => !sel.includes(c)).map((c) => ({ id: c, label: label(c), note: `${C[c].dated_passages}` }))} placeholder="Add a concept" onpick={add} width={150} color="var(--ink-3)" />{/if}
  </span>
  <span class="group">
    <span class="field range" role="group" aria-label="Periods">
      <select bind:value={from} aria-label="From">{#each P as p, k}<option value={k} disabled={k > to}>{p.label}</option>{/each}</select>
      <span class="sep">to</span>
      <select bind:value={to} aria-label="To">{#each P as p, k}<option value={k} disabled={k < from}>{p.label}</option>{/each}</select>
    </span>
    <label class="field">Area <select bind:value={area}><option value="">All</option>{#each areas as a}<option value={a}>{data.area_labels[a] ?? a}</option>{/each}</select></label>
    <label class="field">Naming <select bind:value={school}><option value="">anyone</option>{#each schools as [s, n]}<option value={s}>{label(s)} ({n})</option>{/each}</select></label>
  </span>
  {#if !focus}<span class="grow"></span><span class="seg" role="group" aria-label="Layout"><button aria-pressed={!lanes} onclick={() => (lanes = false)}>Stacked</button><button aria-pressed={lanes} onclick={() => (lanes = true)}>Lanes</button></span>{/if}
</ViewHead>

<div class="lens-body">
  <div class="lens-stage" bind:clientWidth={W} bind:clientHeight={H}>
    <svg class="lens-svg" viewBox="0 0 {W} {H}" role="img" aria-label={focus ? `${label(focus)} through the periods` : "Concepts through the periods of history"} onpointerleave={() => { pointed = null; hideTip(); }}>
      {#each K as k, i}
        <rect x={ml + bw * i} y="0" width={bw} height={H} class="col" class:on={period === k} class:cmp={other === k} role="presentation" onclick={() => clickPeriod(k)} />
        {#if i}<line x1={ml + bw * i} x2={ml + bw * i} y1="36" y2={H - 26} class="edge" />{/if}
        <text x={X(i)} y="16" text-anchor="middle" class="period">{bw < 150 ? cut(P[k].label, Math.floor(bw / 6.4)) : P[k].label}</text>
        {#if bw >= 100}<text x={X(i)} y="31" text-anchor="middle" class="small">{years(k)}</text>{/if}
        <text x={X(i)} y={H - 10} text-anchor="middle" class="small" class:few={st.N[k] < few}>{focus ? `${whole(st.W.get(focus)?.[k] ?? 0)} of ` : ""}{whole(st.N[k])} passages{st.N[k] < few ? " · few" : ""}</text>
      {/each}
      {#if !journey}
        <g class:dim={!!pointed}>
          {#each streams as s (s.c)}
            {#if s.base != null}<line x1={ml} x2={W - mr} y1={s.base} y2={s.base} class="lane" /><text x={ml + 4} y={s.lane} class="lane-name">{label(s.c)}</text>{/if}
            <path d={s.d} fill={color(s.c)} class="stream" class:lit={pointed === s.c} role="presentation"
              onpointermove={(e) => { pointed = s.c; const r = (e.currentTarget as SVGElement).ownerSVGElement!.getBoundingClientRect(); const i = Math.max(0, Math.min(K.length - 1, Math.floor(((e.clientX - r.left) * (W / r.width) - ml) / bw))); const k = K[i];
                showTip(e, `${label(s.c)} · ${P[k].label}`, `${pct(share(st, s.c, k))} of the period's passages`, `${whole(st.W.get(s.c)?.[k] ?? 0)} of ${whole(st.N[k])}`); }}
              onclick={(e) => { e.stopPropagation(); hideTip(); app.lensFocus = s.c; }} />
            {#if s.room >= 15}<text x={s.lx} y={s.ly} text-anchor="middle" class="slabel">{s.base != null ? "" : `${label(s.c)} `}{pct(s.value)}</text>{/if}
          {/each}
        </g>
      {:else}
        <line x1={ml} x2={W - mr} y1={journey.base} y2={journey.base} class="lane" />
        <path d={journey.d} fill={color(focus!)} class="stream" />
        {#each K as k, i}
          <text x={X(i)} y={journey.y1[i] - 5} text-anchor="middle" class="small">{pct(share(st, focus!, k))}</text>
          {#each journey.people[i] as [id, n], j}<text x={X(i)} y={journey.base + 34 + 15 * j} text-anchor="middle" class="person">{cut(label(id), Math.floor(bw / 6.6))} · {n}</text>{/each}
        {/each}
        <text x={ml + 4} y={journey.base + 18} class="head">People of the period</text>
        <text x={ml + 4} y={journey.compTop - 8} class="head">Named in the same passages</text>
        {#each K as _, i}{#if i}
          {#each journey.comp[i] as [o], j}
            {@const pj = journey.comp[i - 1].findIndex(([p]) => p === o)}
            {#if pj >= 0}<path d="M{X(i - 1) + Math.min(bw - 16, 180) / 2},{journey.compTop + pj * 26 + 10} C{(X(i - 1) + X(i)) / 2},{journey.compTop + pj * 26 + 10} {(X(i - 1) + X(i)) / 2},{journey.compTop + j * 26 + 10} {X(i) - Math.min(bw - 16, 180) / 2},{journey.compTop + j * 26 + 10}" class="kept" />{/if}
          {/each}
        {/if}{/each}
        {#each K as k, i}
          {@const w = Math.min(bw - 16, 180)}
          {#each journey.comp[i] as [o, n], j}
            <g class="node" class:kept={journey.kept.has(`${i}|${o}`)} transform="translate({X(i) - w / 2},{journey.compTop + j * 26})" role="presentation"
              onclick={(e) => { e.stopPropagation(); if (C[o]) app.lensFocus = o; else open(o); }}
              onpointermove={(e) => showTip(e, label(o), `${whole(n)} passages with ${label(focus!)} on ${P[k].label}`)} onpointerleave={hideTip}>
              <rect width={w} height="20" rx="6" /><text x="8" y="14">{cut(label(o), Math.floor((w - 30) / 6.4))}</text><text x={w - 6} y="14" text-anchor="end" class="k">{whole(n)}</text>
            </g>
          {:else}<text x={X(i)} y={journey.compTop + 14} text-anchor="middle" class="small">{(st.W.get(focus!)?.[k] ?? 0) ? "too few" : "not named"}</text>{/each}
        {/each}
      {/if}
    </svg>
  </div>
  <Grip name="time" />
  <aside class="lens-side">
    {#if focus}
      {@const m = C[focus]}
      <h2><button class="name" onclick={() => open(focus)}>{label(focus)}</button></h2>
      <p class="sub">{m.area ? data.area_labels[m.area] : "no area"} · <span class="lens-num">{m.passages}</span> passages, <span class="lens-num">{m.dated_passages}</span> placed in history</p>
      <h3>By period</h3>
      <table class="values"><tbody>{#each K as k}<tr class:on={period === k || other === k}><td>{P[k].label}</td><td class="lens-num">{pct(share(st, focus, k))}</td><td class="lens-num small">{whole(st.W.get(focus)?.[k] ?? 0)}/{whole(st.N[k])}</td></tr>{/each}</tbody></table>
      <h3>By episode, in order of publication</h3>
      {@const pmax = Math.max(1, ...publication.map((x) => x.n))}
      <div class="strip">{#each publication as { e, n } (e.id)}<i class:zero={!n} style:height="{(n / pmax) * 100}%" title="{e.code}: {n}"></i>{/each}</div>
      {#if pair}
        <h3>{P[pair[0]].label} and {P[pair[1]].label}</h3>
        {#if test}
          <p class="verdict {outcome(test)}">{OUTCOME_LABEL[outcome(test)]}</p>
          <p class="sub lens-num">{test.q != null ? `q = ${test.q} (p = ${test.p})` : `p = ${test.p}`}{test.control != null ? ` · control ${test.control_q != null ? `q = ${test.control_q}` : `p = ${test.control}`}` : ""} · {test.sentences_a} and {test.sentences_b} sentences{test.blocks_a != null ? ` from ${test.blocks_a} and ${test.blocks_b} episodes` : ""}</p>
          {#each pair as k}{#if m.typical[String(k)]}<h3>Typical sentence · {P[k].label}</h3><Evidence passages={[m.typical[String(k)].passage]} span={m.typical[String(k)]} first={1} />{/if}{/each}
        {:else}<p class="sub">Fewer than {data.settings.min_sentences} sentences in one of the periods.</p>{/if}
      {:else}
        <p class="sub">{m.tests.length ? `Click two periods to compare the wording (${m.tests.filter((t) => outcome(t) === "beyond").length} of ${m.tests.length} pairs differ beyond the control).` : "Too few sentences to compare the wording between periods."}</p>
      {/if}
      {#if period != null && !pair}<h3>Passages · {P[period].label}</h3><Evidence passages={evidence} mark={[focus]} />{/if}
    {:else if period != null}
      <button class="btn quiet" onclick={() => (period = null)}>← Back</button>
      <h2>{P[period].label}</h2>
      <p class="sub">{years(period)} · <span class="lens-num">{whole(st.N[period])}</span> passages from <span class="lens-num">{st.eps[period].size}</span> episodes</p>
      <h3>Concepts most named</h3>
      {#each Object.keys(C).map((c) => [c, share(st, c, period!)] as const).filter((x) => x[1] > 0).sort((a, b) => b[1] - a[1]).slice(0, 10) as [c, s] (c)}
        <button class="lens-row" onclick={() => add(c)} disabled={sel.includes(c)}>{label(c)}<small>{pct(s)}</small></button>
      {/each}
      <h3>People of the period</h3>
      {#each periodPeople(data, st, period, null, 8) as [id, n] (id)}<button class="lens-row" onclick={() => open(id)}>{label(id)}<small>{n}</small></button>{/each}
    {:else}
      <h3>Share of each period's passages</h3>
      <div class="table"><table class="values"><thead><tr><th></th>{#each sel as c}<th title={label(c)}><span class="cname">{label(c)}</span><i style:background={color(c)}></i></th>{/each}</tr></thead>
        <tbody>{#each K as k}<tr><td>{P[k].label}{#if st.N[k] < few}<small> · few</small>{/if}</td>{#each sel as c}<td class="lens-num">{st.N[k] ? pct(share(st, c, k)) : "–"}</td>{/each}</tr>{/each}</tbody></table></div>
      <p class="sub">Click a stream to follow a concept, a period for what it holds.</p>
    {/if}
  </aside>
</div>

<div class="lens-caption">
  <ViewControls docked />
  <span class="figs">
    <span><b>{Object.keys(data.passages).length}</b> passages placed in history</span>
    <span><b>{data.undated}</b> name no dated person and are left out</span>
  </span>
</div>

<style>
  .chips { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  /* A concept drawn: its colour, its name, and a quiet × that shows fully on hover. The followed one
     is underlined in its colour. */
  .tok { display: inline-flex; align-items: center; height: 32px; padding: 0 4px 0 10px; gap: 6px; border-radius: 10px; font-size: 13px; color: var(--ink);
    background: color-mix(in srgb, var(--c) 11%, transparent); transition: background-color var(--quick); }
  .tok:hover { background: color-mix(in srgb, var(--c) 18%, transparent); }
  .tok i { width: 8px; height: 8px; border-radius: 2px; background: var(--c); flex: none; }
  .tok .go, .tok .x { border: 0; background: none; padding: 0; font: inherit; color: inherit; cursor: pointer; }
  .tok .go { font-weight: 500; }
  .tok.on .go { text-decoration: underline 2px var(--c); text-underline-offset: 5px; }
  .tok .x { display: grid; place-items: center; width: 22px; height: 22px; border-radius: 7px; color: var(--ink-3); font-size: 15px; line-height: 1; opacity: 0.7; }
  .tok:hover .x { opacity: 1; }
  .tok .x:hover { color: var(--ink); background: color-mix(in srgb, var(--ink) 8%, transparent); }
  select { max-width: 180px; }
  .col { fill: transparent; cursor: pointer; }
  .col:hover { fill: color-mix(in srgb, var(--ink) 3%, transparent); }
  .col.on { fill: color-mix(in srgb, var(--hue-1) 9%, transparent); }
  .col.cmp { fill: color-mix(in srgb, var(--hue-3) 9%, transparent); }
  .edge { stroke: var(--line); stroke-dasharray: 2 4; }
  .period { font-size: 12.5px; font-weight: 600; fill: var(--ink) !important; }
  .small { font-size: 11px; fill: var(--ink-3) !important; }
  .few { fill: var(--hue-2) !important; }
  .stream { opacity: 0.85; stroke: var(--surface); stroke-width: 1.5; cursor: pointer; transition: opacity var(--quick); }
  .dim .stream:not(.lit) { opacity: 0.25; }
  .slabel { font-size: 12.5px; font-weight: 600; fill: var(--ink) !important; paint-order: stroke; stroke: var(--canvas); stroke-width: 3.5px; stroke-linejoin: round; pointer-events: none; }
  .lane { stroke: var(--line); }
  .lane-name { font-size: 12px; font-weight: 600; fill: var(--ink) !important; }
  .head { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; fill: var(--ink-3) !important; }
  .person { font-size: 11.5px; fill: var(--ink-2) !important; }
  .node { cursor: pointer; }
  .node rect { fill: var(--surface); stroke: var(--line); }
  .node.kept rect { stroke: var(--hue-2); }
  .node:hover rect { stroke: var(--ink-3); }
  .node text { font-size: 11.5px; fill: var(--ink) !important; }
  .node .k { fill: var(--ink-3) !important; font-family: var(--font-data); }
  .kept { fill: none; stroke: var(--hue-2); stroke-width: 1.4; opacity: 0.6; }
  .values { border-collapse: collapse; width: 100%; font-size: 12.5px; }
  .values td, .values th { padding: 3px 6px 3px 0; border-top: 1px solid var(--line); text-align: left; }
  .values td + td { text-align: right; }
  .values tr.on td { font-weight: 600; }
  /* Each column is named, upright above its colour, so the colour never stands alone. */
  .values th { vertical-align: bottom; text-align: right; }
  .values th .cname { display: block; margin-left: auto; writing-mode: vertical-rl; transform: rotate(180deg); max-height: 92px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    font-weight: 500; font-size: 11.5px; color: var(--ink-2); padding-bottom: 4px; }
  .values th i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; }
  .values small { color: var(--hue-2); }
  .table { overflow-x: auto; }
  .strip { display: flex; align-items: flex-end; gap: 1px; height: 36px; border-bottom: 1px solid var(--line); }
  .strip i { flex: 1; background: var(--ink-3); border-radius: 1px 1px 0 0; min-height: 1px; }
  .strip i.zero { background: var(--line); }
  .verdict { margin: 4px 0; font-weight: 600; }
  .verdict.beyond { color: var(--hue-3); }
  .verdict.same { color: var(--ink-2); }
  .name { border: 0; background: none; padding: 0; font: inherit; color: inherit; cursor: pointer; text-align: left; text-decoration: underline; text-decoration-color: var(--line); text-underline-offset: 4px; }
  .lens-row:disabled { opacity: 0.5; cursor: default; }
</style>
