<script lang="ts">
  import ViewControls from "../ViewControls.svelte";
  // Fingerprints: how a thinker is discussed across the areas of philosophy, as one shape, alone
  // or against another thinker. A point's distance from the centre is the ratio to a baseline on
  // a log scale shared by everyone: the middle ring is the baseline, each ring out doubles it.
  import { untrack } from "svelte";
  import { Tween } from "svelte/motion";
  import { cubicOut } from "svelte/easing";
  import { app } from "../../lib/state.svelte.ts";
  import type { Fingerprints } from "../../lib/discover/data.ts";
  import { alike, evidenceOf, radius, score, times, type Basis } from "../../lib/discover/fingerprints.ts";
  import { episodeCount, label, life, mentions, open, portrait } from "../../lib/discover/names.ts";
  import { reducedMotion } from "../../lib/motion.ts";
  import { hideTip, showTip } from "../../lib/discover/tip.svelte.ts";
  import Evidence from "./Evidence.svelte";
  import Info from "./Info.svelte";
  import ViewHead from "./ViewHead.svelte";
  import Avatar from "./Avatar.svelte";
  import Grip from "./Grip.svelte";
  import Picker from "./Picker.svelte";

  let { data }: { data: Fingerprints } = $props();
  const ids = $derived(Object.keys(data.people).sort((a, b) => data.people[b].passages - data.people[a].passages));
  const a = $derived(app.lensFocus && data.people[app.lensFocus] ? app.lensFocus : ids[0]);
  let compare = $state(false);
  let other = $state<string | null>(null);
  const b = $derived(other && other !== a && data.people[other] ? other : ids.find((x) => x !== a)!);
  let basis = $state<Basis>("archive");
  let axis = $state<number | null>(null);
  const thin = $derived(data.settings.thin_passages);
  const n = $derived(data.areas.length);

  const S = 600, cx = S / 2, cy = S / 2, R = 200;
  const angle = (i: number) => -Math.PI / 2 + (i * 2 * Math.PI) / n;
  const point = (i: number, r: number) => [cx + r * Math.cos(angle(i)), cy + r * Math.sin(angle(i))] as const;
  const radii = (id: string) => data.people[id].areas.map((x) => radius(score(x, basis), R));
  const zero = () => Array(n).fill(radius(0, R) * 0.2);
  // Shapes grow from where they stood, so a change of thinker or baseline reads as a change of shape.
  const tweenA = new Tween<number[]>(zero(), { duration: 650, easing: cubicOut });
  const tweenB = new Tween<number[]>(zero(), { duration: 650, easing: cubicOut });
  $effect(() => { const rs = radii(a); untrack(() => tweenA.set(rs, { duration: reducedMotion() ? 0 : 650 })); });
  $effect(() => { const rs = compare ? radii(b) : zero(); untrack(() => tweenB.set(rs, { duration: reducedMotion() ? 0 : 650 })); });
  const shape = (rs: number[]) => rs.map((r, i) => point(i, r).join(",")).join(" ");
  const who = $derived(compare ? [["a", a], ["b", b]] as const : [["a", a]] as const);
  const similar = $derived(alike(data, a, basis));
  const baseWord = $derived(basis === "archive" ? "the archive" : "own episodes");
  const tipLines = (id: string, i: number) => {
    const x = data.people[id].areas[i], ev = evidenceOf(x, thin);
    return ev === "none" ? ["no passage, no evidence"] : [`${times(score(x, basis))} ${baseWord}`, `${x.passages} passage${x.passages > 1 ? "s" : ""}${ev === "thin" ? " · uncertain" : ""}`];
  };
  const maxPassages = $derived(Math.max(...ids.map((id) => data.people[id].passages)));
  const maxEpisodes = $derived(Math.max(...ids.map((id) => episodeCount(id))));
  const ruleShare = $derived.by(() => { const t = Object.values(data.mentions_by_rule).reduce((s, v) => s + v, 0) || 1; return (k: string) => Math.round((100 * (data.mentions_by_rule[k] ?? 0)) / t); });
</script>

<ViewHead title="Fingerprints" dot="var(--hue-3)" claim="Computed from the concepts named with each thinker"
  summary="How each thinker is discussed across nine areas of philosophy, as one shape. The further a point reaches out, the more the podcast discusses that thinker together with the area, compared with the archive as a whole. It shows thematic association in the podcast, not importance or skill.">
  {#snippet info()}
    <h4>Areas</h4><p>{data.taxonomy}. Each area is described by its usual terms (below).</p>
    <h4>Concepts in areas</h4><p>By name ({ruleShare("named")}% of concept mentions); left out as traditions ("…ism", "…philosophy", {ruleShare("tradition")}%); by meaning, nearest area by name and sentences of use when it leads by {data.settings.margin} ({ruleShare("meaning")}%); otherwise left out as unsure ({ruleShare("unsure")}%).</p>
    <h4>Scores</h4><p>Each passage naming the thinker counts once, shared over the areas of its concepts ({data.passages_with_area} of {data.passages} passages have an area). Ratio to the baseline, log scale, pulled towards it by {data.settings.alpha} passages. Thinkers with {data.settings.min_mentions}+ mentions and {data.settings.min_passages}+ such passages.</p>
    <table><thead><tr><th>Area</th><th>Archive</th><th>Terms</th></tr></thead><tbody>
      {#each data.areas as x}<tr><td>{x.label}</td><td class="lens-num">{Math.round(x.archive * 100)}%</td><td>{x.terms.slice(0, 8).join(", ")}…</td></tr>{/each}
    </tbody></table>
  {/snippet}
  <span class="seg" role="group" aria-label="Mode"><button aria-pressed={!compare} onclick={() => { compare = false; axis = null; }}>One thinker</button><button aria-pressed={compare} onclick={() => (compare = true)}>Compare two</button></span>
  <span class="pick a"><Picker big width={220} items={ids.map((id) => ({ id, label: label(id), note: `${data.people[id].passages}`, img: portrait(id) }))} value={a} placeholder="Choose a thinker" onpick={(id) => (app.lensFocus = id)} /></span>
  {#if compare}<span class="lens-key">and</span><span class="pick b"><Picker big width={220} color="var(--hue-3)" items={ids.filter((id) => id !== a).map((id) => ({ id, label: label(id), note: `${data.people[id].passages}`, img: portrait(id) }))} value={b} placeholder="Compare with" onpick={(id) => (other = id)} /></span>{/if}
  <!-- The baseline is a setting of the chart, not a second way of exploring: a quiet field. -->
  <label class="field group" title="Each area against how often the whole archive, or the thinker's own episodes, discuss it">Compared with <select bind:value={basis}><option value="archive">the whole archive</option><option value="episodes">the thinker's own episodes</option></select></label>
</ViewHead>

<div class="lens-body fx">
  <aside class="ids">
    {#each who as [role, id] (role + id)}
      <div class="idcard {role}" class:small={compare}>
        <button class="portrait" onclick={() => open(id)} aria-label="Open {label(id)}">{#if portrait(id)}<img src={portrait(id)} alt="" />{:else}{label(id)[0]}{/if}</button>
        <h2>{label(id)}</h2>
        <div class="lifespan lens-num">{life(id)}</div>
        {#if !compare}
          <div class="cover">
            <div>Passages behind the shape<b>{data.people[id].passages}</b><i style:--w="{Math.round((100 * data.people[id].passages) / maxPassages)}%"></i></div>
            <div>Episodes<b>{episodeCount(id)}</b><i style:--w="{Math.round((100 * episodeCount(id)) / maxEpisodes)}%"></i></div>
            <div>Mentions<b>{mentions(id)}</b></div>
          </div>
        {/if}
        {#if data.people[id].passages < 15}<p class="thin-note">Only {data.people[id].passages} passages: a sketch.</p>{/if}
      </div>
    {/each}
  </aside>
  <div class="lens-stage chart">
    <svg class="lens-svg" viewBox="-110 0 {S + 220} {S}" role="img" aria-label="Fingerprint of {label(a)}{compare ? ` and ${label(b)}` : ''}">
      {#each [[-1, "½×"], [0, baseWord], [1, "2×"], [2, "4×"]] as [s, t]}
        <polygon points={shape(Array(n).fill(radius(+s, R)))} class="ring" class:base={s === 0} />
        <text x={point(0, radius(+s, R))[0] - 7} y={point(0, radius(+s, R))[1] - 4} text-anchor="end" class="ring-label">{t}</text>
      {/each}
      {#each data.areas as _, i}<line x1={cx} y1={cy} x2={point(i, R)[0]} y2={point(i, R)[1]} class="spoke" class:on={axis === i} />{/each}
      {#if compare}<polygon points={shape(tweenB.current)} class="shape b" />{/if}
      <polygon points={shape(tweenA.current)} class="shape a" />
      {#each who as [role, id]}
        {@const rs = role === "a" ? tweenA.current : tweenB.current}
        {#each data.people[id].areas as x, i}
          <circle cx={point(i, rs[i])[0]} cy={point(i, rs[i])[1]} r="5" class="vtx {role} {evidenceOf(x, thin)}" role="presentation"
            onpointermove={(e) => showTip(e, `${label(id)} · ${data.areas[i].label}`, ...tipLines(id, i))} onpointerleave={hideTip} onclick={() => (axis = i)} />
        {/each}
      {/each}
      {#each data.areas as x, i}
        {@const [lx, ly] = point(i, R + 28)}
        {@const c = Math.cos(angle(i))}
        <text x={lx} y={ly + 4} text-anchor={c > 0.3 ? "start" : c < -0.3 ? "end" : "middle"} class="axis-label" class:on={axis === i} role="button" tabindex="0"
          onclick={() => (axis = axis === i ? null : i)} onkeydown={(e) => e.key === "Enter" && (axis = i)}>{x.label}</text>
      {/each}
    </svg>
    <div class="legend">
      {#if compare}<span class="lens-key"><i class="sw a"></i>{label(a)}</span><span class="lens-key"><i class="sw b"></i>{label(b)}</span>{/if}
      <span class="lens-key"><svg width="12" height="12"><circle cx="6" cy="6" r="4.5" class="vtx a ok" /></svg>{thin}+ passages</span>
      <span class="lens-key"><svg width="12" height="12"><circle cx="6" cy="6" r="4.5" class="vtx a thin" /></svg>fewer, uncertain</span>
      <span class="lens-key"><svg width="12" height="12"><circle cx="6" cy="6" r="4.5" class="vtx a none" /></svg>no passage</span>
    </div>
  </div>
  <Grip name="fingerprints" />
  <aside class="lens-side">
    {#if axis != null}
      {@const area = data.areas[axis]}
      <button class="btn quiet" onclick={() => (axis = null)}>← Back</button>
      <h2>{area.label}</h2>
      <p class="sub"><span class="lens-num">{Math.round(area.archive * 100)}%</span> of the archive</p>
      {#each who as [role, id]}
        {@const x = data.people[id].areas[axis]}
        <h3><i class="sw {role}"></i> {label(id)} · {evidenceOf(x, thin) === "none" ? "no evidence" : `${times(score(x, basis))} ${baseWord}`}</h3>
        {#if x.passages}
          <div class="tags">{#each x.concepts as [c, k]}<button class="tag" class:meaning={data.concepts[c]?.rule === "meaning"} title={data.concepts[c]?.rule === "meaning" ? "Placed here by meaning" : "Named as a term of this area"} onclick={() => open(c)}>{label(c)}<small>{k}</small></button>{/each}</div>
          <Evidence passages={x.evidence} mark={[id, ...x.concepts.map(([c]) => c)]} first={2} />
        {/if}
      {/each}
    {:else if compare}
      <h3>Where they differ</h3>
      {@const rows = data.areas.map((x, i) => ({ x, i, d: score(data.people[a].areas[i], basis) - score(data.people[b].areas[i], basis) })).sort((p, q) => Math.abs(q.d) - Math.abs(p.d))}
      {@const m = Math.max(1, ...rows.map((r) => Math.abs(r.d)))}
      <div class="diff head"><span>{label(a)}</span><span></span><span>{label(b)}</span></div>
      {#each rows as r}
        <button class="diff" onclick={() => (axis = r.i)}><span class="l">{#if r.d > 0}<i style:width="{Math.round((100 * r.d) / m)}%"></i>{/if}</span><span class="n">{r.x.label}</span><span class="r">{#if r.d < 0}<i style:width="{Math.round((-100 * r.d) / m)}%"></i>{/if}</span></button>
      {/each}
      <p class="sub">Shapes alike: <span class="lens-num">{similar.find((s) => s.id === b)?.c.toFixed(2)}</span> (cosine)</p>
    {:else}
      <h3>Most alike shapes</h3>
      {#each similar.slice(0, 5) as s (s.id)}<button class="lens-row" onclick={() => { other = s.id; compare = true; }}><Avatar id={s.id} />{label(s.id)}<small>{s.c.toFixed(2)}</small></button>{/each}
      <h3>Most unlike</h3>
      {#each similar.slice(-3).reverse() as s (s.id)}<button class="lens-row" onclick={() => { other = s.id; compare = true; }}><Avatar id={s.id} />{label(s.id)}<small>{s.c.toFixed(2)}</small></button>{/each}
    {/if}
  </aside>
</div>

<div class="lens-caption">
  <ViewControls docked />
  <span class="figs">
    <span><b>{ids.length}</b> thinkers with a shape</span>
    <span><b>{data.passages_with_area}</b> of <b>{data.passages}</b> passages with an area</span>
  </span>
</div>

<style>
  /* The prototype's three columns: profile, a radar as large as the window allows, evidence. */
  .fx { grid-template-columns: clamp(220px, 15vw, 300px) minmax(0, 1fr) 12px var(--side-w, clamp(320px, 24vw, 500px)); }
  .fx:global(.closed) { grid-template-columns: clamp(220px, 15vw, 300px) minmax(0, 1fr) 12px 0 !important; }
  /* The thinker stands on the page beside the chart, not in a card of its own: the chart is the one framed object. */
  .ids { display: flex; flex-direction: column; gap: 18px; padding: 22px 16px 22px 4px; margin-right: 14px; overflow: auto; min-height: 0; }
  .idcard { display: flex; flex-direction: column; align-items: center; text-align: center; gap: 4px; --pc: var(--hue-1); }
  .idcard.b { --pc: var(--hue-3); padding-top: 18px; border-top: 1px solid var(--line); }
  .portrait { width: 132px; height: 132px; border-radius: 50%; border: 0; padding: 0; overflow: hidden; cursor: pointer; margin-bottom: 10px; display: grid; place-items: center; background: var(--pc); color: #fff; font: 600 48px var(--font-read);
    box-shadow: 0 0 0 4px var(--bg), 0 0 0 6px var(--pc), 0 10px 30px color-mix(in srgb, var(--pc) 30%, transparent); }
  .portrait img { width: 100%; height: 100%; object-fit: cover; object-position: top; }
  .idcard.small .portrait { width: 92px; height: 92px; font-size: 34px; }
  .idcard h2 { font-family: var(--font-read); font-size: clamp(19px, 1.5vw, 23px); line-height: 1.15; margin: 0; font-weight: 600; text-wrap: balance; letter-spacing: -0.01em; }
  .lifespan { color: var(--ink-2); font-size: 12.5px; }
  .cover { width: 100%; margin-top: 14px; display: grid; gap: 8px; text-align: left; }
  .cover div { display: grid; grid-template-columns: 1fr auto; gap: 2px 8px; font-size: 12px; color: var(--ink-3); }
  .cover b { font-family: var(--font-data); font-weight: 400; color: var(--ink); font-size: 12.5px; }
  .cover i { grid-column: 1 / -1; height: 2px; border-radius: 2px; background: color-mix(in srgb, var(--ink) 10%, transparent); overflow: hidden; }
  .cover i::after { content: ""; display: block; height: 100%; width: var(--w); background: var(--pc); border-radius: 2px; }
  .thin-note { margin: 8px 0 0; font-size: 12px; color: var(--hue-2); }
  @media (max-width: 900px) {
    .fx, .fx:global(.closed) { grid-template-columns: minmax(0, 1fr) !important; grid-template-rows: auto minmax(420px, 1fr) auto; }
    .ids { margin-right: 0; }
    .ids { flex-direction: row; padding: 12px; }
    .idcard { flex-direction: row; text-align: left; gap: 10px; flex: 1; }
    .idcard.b { padding-top: 0; border-top: 0; }
    .portrait, .idcard.small .portrait { width: 56px; height: 56px; font-size: 22px; margin: 0; flex: none; }
    .idcard h2 { font-size: 17px; }
    .cover { display: none; }
  }
  /* As in the prototype, the radar sits on a glass card rather than on the soft stage. */
  .chart { display: grid; grid-template-rows: minmax(0, 1fr) auto; padding: 10px 10px 14px; background: var(--glass); backdrop-filter: blur(16px) saturate(1.2); -webkit-backdrop-filter: blur(16px) saturate(1.2); box-shadow: var(--shadow); }
  .chart svg { max-height: 100%; }
  .ring { fill: none; stroke: var(--line); }
  .ring.base { stroke: var(--ink-3); stroke-dasharray: 3 4; }
  .ring-label { font-size: 10.5px; fill: var(--ink-3) !important; }
  .spoke { stroke: var(--line); }
  .spoke.on { stroke: var(--ink-2); }
  .shape { stroke-width: 2; stroke-linejoin: round; }
  .shape.a { fill: color-mix(in srgb, var(--hue-1) 18%, transparent); stroke: var(--hue-1); }
  .shape.b { fill: color-mix(in srgb, var(--hue-3) 16%, transparent); stroke: var(--hue-3); }
  .vtx { cursor: pointer; stroke: var(--surface); stroke-width: 2; }
  .vtx.a { fill: var(--hue-1); } .vtx.b { fill: var(--hue-3); }
  .vtx.thin { fill: var(--surface) !important; stroke-width: 2; }
  .vtx.a.thin { stroke: var(--hue-1); } .vtx.b.thin { stroke: var(--hue-3); }
  .vtx.none { fill: var(--surface) !important; stroke: var(--ink-3); stroke-dasharray: 2 2; }
  .axis-label { font-size: 13px; font-weight: 500; fill: var(--ink) !important; cursor: pointer; }
  .axis-label.on { text-decoration: underline; }
  .legend { display: flex; flex-wrap: wrap; gap: 6px 16px; justify-content: center; padding: 8px 12px 12px; }
  .sw { display: inline-block; width: 12px; height: 3px; border-radius: 2px; vertical-align: middle; }
  .sw.a { background: var(--hue-1); } .sw.b { background: var(--hue-3); }
  .who { display: flex; gap: 12px; align-items: center; }
  .who img { width: 56px; height: 56px; border-radius: 50%; object-fit: cover; object-position: top; flex: none; }
  .name { border: 0; background: none; padding: 0; font: inherit; color: inherit; cursor: pointer; text-align: left; text-decoration: underline; text-decoration-color: var(--line); text-underline-offset: 4px; }
  .tags { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 6px; }
  .tag { display: inline-flex; gap: 5px; align-items: baseline; border: 1px solid var(--line); border-radius: 999px; padding: 1px 8px; background: var(--surface); font: inherit; font-size: 12px; color: var(--ink); cursor: pointer; }
  .tag.meaning { border-style: dashed; }
  .tag small { color: var(--ink-3); font-family: var(--font-data); }
  .diff { display: grid; grid-template-columns: 1fr 110px 1fr; gap: 6px; align-items: center; width: 100%; border: 0; background: none; padding: 3px 0; font: inherit; color: var(--ink); cursor: pointer; }
  .diff.head { font-size: 11.5px; color: var(--ink-3); cursor: default; }
  .diff.head span:first-child { text-align: right; }
  .diff .n { text-align: center; font-size: 12.5px; }
  .diff .l { display: flex; justify-content: flex-end; }
  .diff i { display: block; height: 8px; border-radius: 4px; }
  .diff .l i { background: var(--hue-1); } .diff .r i { background: var(--hue-3); }
  h3 .sw { width: 10px; }
</style>
