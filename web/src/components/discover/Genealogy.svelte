<script lang="ts">
  import ViewControls from "../ViewControls.svelte";
  // Genealogy: the stated relations of building on and arguing against around one thinker,
  // earlier thinkers to the left, later ones to the right.
  import { app } from "../../lib/state.svelte.ts";
  import type { Genealogy } from "../../lib/discover/data.ts";
  import { degrees, family } from "../../lib/discover/genealogy.ts";
  import { label, life, open, portrait } from "../../lib/discover/names.ts";
  import { hideTip, showTip } from "../../lib/discover/tip.svelte.ts";
  import Evidence from "./Evidence.svelte";
  import Info from "./Info.svelte";
  import ViewHead from "./ViewHead.svelte";
  import Grip from "./Grip.svelte";
  import Picker from "./Picker.svelte";

  let { data }: { data: Genealogy } = $props();
  type Line = Genealogy["lines"][number];
  const degree = $derived(degrees(data.lines));
  const people = $derived([...degree.keys()].sort((a, b) => degree.get(b)! - degree.get(a)! || label(a).localeCompare(label(b))));
  const centre = $derived(app.lensFocus && degree.has(app.lensFocus) ? app.lensFocus : people[0]);
  const fam = $derived(family(data.lines, centre));
  let line = $state<Line | null>(null);
  $effect(() => { void centre; line = null; });

  let W = $state(900), H = $state(560);
  // What a flag says (views/genealogy.py, chronology). The lifetimes are Wikidata's.
  const FLAG: Record<string, string> = {
    born_after_death: "The lifetimes on record do not fit: one of the two was born after the other died.",
    order_reversed: "The lifetimes on record put the one built on more than a generation later.",
    no_overlap: "The lifetimes on record do not overlap, which this relation needs.",
  };
  const NAMES: Record<number, string> = { [-2]: "Two steps earlier", [-1]: "Builds on", 1: "Built on by", 2: "Two steps later" };
  const middle = (id: string) => data.people.find((p) => p.id === id)?.middle ?? Infinity;
  const pos = $derived.by(() => {
    const out = new Map<string, { x: number; y: number }>();
    const colW = W / fam.columns.length;
    fam.columns.forEach(([, ids], ci) => {
      const sorted = [...ids].sort((a, b) => middle(a) - middle(b) || label(a).localeCompare(label(b)));
      sorted.forEach((id, ri) => out.set(id, { x: colW * (ci + 0.5), y: 64 + (H - 96) * (sorted.length === 1 ? 0.5 : ri / (sorted.length - 1)) }));
    });
    return out;
  });
  const colW = $derived(W / Math.max(1, fam.columns.length));
  // Narrow columns show faces only; the name is on hover, in the side panel and read aloud.
  const compact = $derived(colW < 130);
  const centreAt = $derived(fam.columns.findIndex(([d]) => d === 0));
  const curve = (l: Line) => { const a = pos.get(l.earlier)!, b = pos.get(l.later)!, m = (a.x + b.x) / 2; return `M${a.x},${a.y} C${m},${a.y} ${m},${b.y} ${b.x},${b.y}`; };
  const earlierOf = $derived(data.lines.filter((l) => l.later === centre));
  const laterOf = $derived(data.lines.filter((l) => l.earlier === centre));
  // The lines of one side, grouped by their relation, in the order each first occurs; building on
  // before arguing against, and within a group the best attested first.
  function byRelation<L extends { label: string; kind: string; evidence: unknown[] }>(lines: L[]) {
    const groups = new Map<string, { label: string; against: boolean; lines: L[] }>();
    for (const l of lines) {
      if (!groups.has(l.label)) groups.set(l.label, { label: l.label, against: l.kind === "against", lines: [] });
      groups.get(l.label)!.lines.push(l);
    }
    for (const g of groups.values()) g.lines.sort((a, b) => b.evidence.length - a.evidence.length);
    return [...groups.values()].sort((a, b) => Number(a.against) - Number(b.against));
  }
</script>

<ViewHead title="Who built on whom" claim="Said in the podcast, checked against the passage"
  summary="The lines of thought the podcast states: building on (influenced by, student of, commented on) and arguing against (criticized, rejected). Earlier thinkers stand to the left, later ones to the right. Choose anyone to put them in the middle; click a line for the passage that says it.">
  {#snippet info()}
    <h4>Lines</h4><p>Relations the podcast states and the verification step supports: building on ({data.settings.builds_on.join(", ").replaceAll("_", " ")}) and arguing against ({data.settings.against.join(", ").replaceAll("_", " ")}).</p>
    <h4>Direction</h4><p>From the earlier thinker to the later one. For building on, the predicate says which is later; for arguing against, the lifetimes decide when both are known.</p>
    <h4>Columns</h4><p>Up to two steps each way; a busy column keeps the nine with most relations.</p>
  {/snippet}
  <Picker items={people.map((id) => ({ id, label: label(id), note: `${degree.get(id)}`, img: portrait(id) }))} value={centre} placeholder="Choose a thinker" big width={240} onpick={(id) => (app.lensFocus = id)} />
</ViewHead>

<div class="lens-body">
  <div class="lens-stage" bind:clientWidth={W} bind:clientHeight={H}>
    <svg class="lens-svg" viewBox="0 0 {W} {H}" aria-hidden="true">
      {#each fam.lines as l}
        <path d={curve(l)} class="ln {l.kind}" class:flagged={!!l.flags?.length} class:on={line === l} />
        <path d={curve(l)} class="hit" onpointermove={(e) => showTip(e, `${label(l.later)} ${l.label} ${label(l.earlier)}`, `${l.evidence.length} passage${l.evidence.length > 1 ? "s" : ""}`)}
          onpointerleave={hideTip} onclick={() => (line = l)} role="presentation" />
      {/each}
    </svg>
    {#if compact}
      {#if centreAt > 0}<div class="col" style:left="{(colW * centreAt) / 2}px">Earlier</div>{/if}
      {#if centreAt < fam.columns.length - 1}<div class="col" style:left="{colW * (centreAt + 1) + (colW * (fam.columns.length - centreAt - 1)) / 2}px">Later</div>{/if}
    {:else}
      {#each fam.columns as [d], ci}{#if d}<div class="col" style:left="{colW * (ci + 0.5)}px">{NAMES[d] ?? ""}</div>{/if}{/each}
    {/if}
    {#each [...pos] as [id, p] (id)}
      <button class="node" class:compact class:centre={id === centre} aria-label={label(id)} title={compact ? label(id) : undefined} style:left="{p.x}px" style:top="{p.y}px" style:max-width="{Math.round(colW - 14)}px" onclick={() => (app.lensFocus = id)}>
        {#if portrait(id)}<img src={portrait(id)} alt="" loading="lazy" />{:else}<span class="ini">{label(id)[0]}</span>{/if}
        <span><b>{label(id)}</b><small>{life(id)}</small></span>
      </button>
    {/each}
  </div>
  <Grip name="genealogy" />
  <aside class="lens-side">
    {#if line}
      <button class="btn quiet" onclick={() => (line = null)}>← {label(centre)}</button>
      <h2>{label(line.later)} {line.label} {label(line.earlier)}</h2>
      <p class="sub">{life(line.later)} · {life(line.earlier)}</p>
      {#if line.flags?.length}<p class="flag">{line.flags.map((f) => FLAG[f]).join(" ")} The line is kept: the passage may still say it, and the direction, the identity of one of the two or the dates may be wrong.</p>{/if}
      <Evidence passages={line.evidence} mark={[line.later, line.earlier]} />
    {:else}
      <div class="who">
        {#if portrait(centre)}<img src={portrait(centre)} alt="" />{/if}
        <div><h2><button class="name" onclick={() => open(centre)}>{label(centre)}</button></h2><p class="sub">{life(centre)} · <span class="lens-num">{degree.get(centre)}</span> relations</p></div>
      </div>
      <!-- Grouped by what is said of them, so each relation is named once: building on first, then arguing against. -->
      {#if earlierOf.length}<h3>Builds on or answers</h3>{#each byRelation(earlierOf) as g (g.label)}<p class="rel" class:against={g.against}>{g.label}</p>{#each g.lines as l}<button class="lens-row" onclick={() => (line = l)}>{label(l.earlier)}<small>{l.evidence.length}</small></button>{/each}{/each}{/if}
      {#if laterOf.length}<h3>Built on or answered by</h3>{#each byRelation(laterOf) as g (g.label)}<p class="rel" class:against={g.against}>{g.label}</p>{#each g.lines as l}<button class="lens-row" onclick={() => (line = l)}>{label(l.later)}<small>{l.evidence.length}</small></button>{/each}{/each}{/if}
    {/if}
  </aside>
</div>

<div class="lens-caption">
  <ViewControls docked />
  <span class="key"><svg width="26" height="10" aria-hidden="true"><path d="M1 5H25" stroke="var(--ink-2)" stroke-width="1.8" /></svg>builds on</span>
  <span class="key"><svg width="26" height="10" aria-hidden="true"><path d="M1 5H25" stroke="var(--hue-2)" stroke-width="1.8" stroke-dasharray="5 4" /></svg>argues against</span>
  {#if data.checks?.flagged}<span class="key"><svg width="26" height="10" aria-hidden="true"><path d="M1 5H25" stroke="var(--ink-2)" stroke-width="1.8" stroke-dasharray="1.5 4" opacity="0.6" /></svg>lifetimes do not fit</span>{/if}
  <span class="figs">
    <span><b>{data.lines.length}</b> relations between <b>{data.people.length}</b> people</span>
    <span><b>{data.lines.filter((l) => l.kind === "builds_on").length}</b> of building on, <b>{data.lines.filter((l) => l.kind === "against").length}</b> of arguing against</span>
    {#if data.checks}<span><b>{data.checks.checked}</b> checked against both lifetimes, <b>{data.checks.flagged}</b> do not fit</span>{/if}
  </span>
</div>

<style>
  .ln { fill: none; stroke: var(--ink-2); stroke-width: 1.6; opacity: 0.55; transition: opacity var(--quick), stroke-width var(--quick); }
  .ln.against { stroke: var(--hue-2); stroke-dasharray: 5 4; opacity: 0.75; }
  .ln.flagged { stroke-dasharray: 1.5 4; opacity: 0.5; }
  .flag { font-size: 12.5px; color: var(--ink-2); background: var(--surface-2); border-radius: 8px; padding: 6px 10px; margin: 8px 0; }
  .ln.on { stroke-width: 3; opacity: 1; }
  .hit { fill: none; stroke: transparent; stroke-width: 12; cursor: pointer; pointer-events: stroke; }
  .lens-stage :global(svg) { position: absolute; inset: 0; }
  .col { position: absolute; top: 12px; transform: translateX(-50%); font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--ink-3); white-space: nowrap; }
  /* A node takes its natural width (up to the column), so one near the right edge is not squeezed by
     the room left between its place and the edge before it is centred. */
  .node { width: max-content; }
  .node { position: absolute; transform: translate(-50%, -50%); display: flex; align-items: center; gap: 8px; padding: 4px 10px 4px 4px; border: 1px solid var(--line); border-radius: 999px;
    background: var(--surface); cursor: pointer; color: var(--ink); font: inherit; text-align: left; box-shadow: var(--shadow-s);
    transition: left var(--slow) var(--ease), top var(--slow) var(--ease), border-color var(--quick), transform var(--quick) var(--spring); }
  .node:hover { border-color: var(--ink-3); transform: translate(-50%, -50%) scale(1.03); }
  .node.centre { border-color: var(--accent); border-width: 2px; }
  .node img, .ini { width: 30px; height: 30px; border-radius: 50%; object-fit: cover; object-position: top; flex: none; }
  .ini { display: grid; place-items: center; background: var(--surface-2); font-weight: 600; color: var(--ink-2); }
  .node > span:last-child { display: grid; min-width: 0; }
  .node.compact { padding: 3px; gap: 0; }
  .node.compact > span:last-child { display: none; }
  .node b { font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-weight: 600; }
  .node small { font-size: 11px; color: var(--ink-3); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .who { display: flex; gap: 12px; align-items: center; }
  .who img { width: 56px; height: 56px; border-radius: 50%; object-fit: cover; object-position: top; flex: none; }
  .name { border: 0; background: none; padding: 0; font: inherit; color: inherit; cursor: pointer; text-align: left; text-decoration: underline; text-decoration-color: var(--line); text-underline-offset: 4px; }
  b { font-weight: 600; color: var(--ink-2); }
  /* A relation names the group of people under it; arguing against is set in its colour and with a dash, as its lines are. */
  .rel { margin: 10px 0 2px 8px; font-family: var(--font-read); font-style: italic; font-size: 13.5px; color: var(--ink-2); }
  .rel.against { color: var(--hue-2); }
  .rel.against::before { content: "– "; }
</style>
