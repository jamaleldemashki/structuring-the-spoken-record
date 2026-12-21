<script lang="ts">
  import { app } from "../lib/state.svelte.ts";
  import { evidenceInView } from "../lib/filters.ts";
  import { plural } from "../lib/format.ts";
  import { closestFirst, contextOf, DEFAULT_CONTEXTUAL } from "../lib/strength.ts";
  import type { Edge } from "../lib/types.ts";
  import Quote from "./Quote.svelte";
  import TopicLink from "./TopicLink.svelte";

  let { edge }: { edge: Edge } = $props();
  const idx = $derived(app.idx!);
  const a = $derived(idx.entity.get(edge.source)!);
  const b = $derived(idx.entity.get(edge.target)!);
  // Passages that name the two in one sentence first: there the podcast more often speaks of both at once.
  const evidence = $derived(closestFirst(edge, evidenceInView(edge, app.vp)));
  // What the pair's evidence is inside the filters, in counts a reader can check in the passages
  // below, and across the whole archive when the filters leave some out (strength.ts, `qualify`).
  const context = $derived.by(() => {
    if (edge.kind !== "co_discussed") return [];
    const policy = app.ds?.site.contextual ?? DEFAULT_CONTEXTUAL;
    const episodeOf = (p: string) => idx.passage.get(p)?.episode_id;
    const c = contextOf(edge, episodeOf, app.vp, policy), whole = contextOf(edge, episodeOf, undefined, policy);
    const lines: string[] = [];
    if (!c.count) lines.push("No passage naming both falls within the current filters.");
    else if (c.gap === null) lines.push(`Both are named in the same ${plural(c.count, "passage")}.`);
    else if (c.evidenceClass === "weak") lines.push(`Named together once, several sentences apart: a weak association, ${app.filters?.weak ? "drawn only because weak associations are included" : "left out of the map unless weak associations are included (Filters)"}.`);
    else if (c.evidenceClass === "repeated") lines.push(`Named together in ${plural(c.count, "passage")}, never in the same or the next sentence.`);
    else lines.push([c.same ? `Named in the same sentence in ${plural(c.same, "passage")}` : "",
      c.adjacent ? `${c.same ? "in" : "Named in"} adjacent sentences in ${plural(c.adjacent, "passage")}` : "",
      c.far ? `further apart in ${plural(c.far, "other passage")}` : ""].filter(Boolean).join(", ") + ".");
    if (c.episodes > 1) lines.push(`Discussed together in ${plural(c.episodes, "episode")}.`);
    if (c.count < whole.count) lines.push(`In the whole archive: ${plural(whole.count, "passage")} from ${plural(whole.episodes, "episode")}${whole.evidenceClass !== c.evidenceClass && whole.same ? `, ${whole.same} of them naming both in one sentence` : ""}.`);
    const named = app.ds?.edges.some((ed) => ed.kind === "relation" && ((ed.source === edge.source && ed.target === edge.target) || (ed.source === edge.target && ed.target === edge.source)));
    lines.push(named ? "Their named relation is shown on its own: these passages need not say it." : "No relation between them was extracted: being named together says nothing about how they are related.");
    return lines;
  });
  // How much a relation rests on, in counts a reader can check in the passages below.
  const basis = $derived.by(() => {
    if (edge.kind !== "relation" || !edge.support) return "";
    if (edge.experimental) return `Read from ${plural(edge.support.passages, "passage")} in ${plural(edge.support.episodes, "episode")}.`;
    const s = edge.support, pronoun = s.passages - s.named_passages;
    return [`Found in ${plural(s.passages, "passage")} from ${plural(s.episodes, "episode")} of the whole archive.`,
      pronoun ? `In ${pronoun} of them one of the two is named only by a pronoun.` : "",
      s.contradicted ? `In ${plural(s.contradicted, "other passage")} the second model read the opposite.` : ""].filter(Boolean).join(" ");
  });
  // Whose claim a relation between two ideas is, in the words of the panel.
  const whose = $derived(edge.kind === "relation" && edge.experimental
    ? [...(edge.attributed_to ?? []).map((t) => idx.entity.get(t)?.label).filter(Boolean), ...(edge.narrator ? ["the narrator"] : [])].join(", ")
    : "");
  const source = $derived(edge.kind === "co_discussed"
    ? context.join(" ")
    : edge.kind === "relation" && edge.experimental
      ? `A relation between two ideas, as ${whose || "someone"} puts it in the podcast: their position, not a fact about the ideas. Read from the sentence by rules and checked by a second model. Experimental and unreviewed; the views do not use it.`
    : edge.status === "nli_supported"
      ? "Extracted from the transcript and checked against the passage by a second model. Still unreviewed."
      : "Extracted from the transcript by a model. Not yet checked.");
  // With the exact quote (exports with the discourse step), the two names of that sentence and the
  // sentence itself; otherwise every mention of the two in the passage.
  const quoteOf = (p: string) => (edge.kind === "relation" ? edge.quotes?.find((q) => q.passage_id === p) : undefined);
  const ranges = (p: string) => {
    const q = quoteOf(p);
    if (q && q.ends.length) return q.ends.map(([start, end]) => ({ start, end }));
    return [...a.occurrences, ...b.occurrences].filter((o) => o.passage_id === p);
  };
  const sentenceOf = (p: string) => { const s = quoteOf(p)?.sentence; return s ? { start: s[0], end: s[1] } : null; };
  // A pair with a named relation is drawn once, as the relation. How often the two are named together
  // is said here, kept apart from the relation's own evidence: those passages need not say it.
  const together = $derived(edge.kind === "relation"
    ? app.ds?.edges.find((ed) => ed.kind === "co_discussed" && ((ed.source === edge.source && ed.target === edge.target) || (ed.source === edge.target && ed.target === edge.source))) ?? null
    : null);
  const togetherInView = $derived(together ? evidenceInView(together, app.vp).length : 0);
</script>

<p class="eyebrow">{edge.kind === "co_discussed" ? "Discussed together" : edge.experimental ? "Relation between ideas · experimental" : "Relation"}</p>
<h2 class="serif">
  <TopicLink id={a.id} /> <span class="verb">{edge.kind === "co_discussed" ? "and" : `${edge.label}`}</span> <TopicLink id={b.id} />
</h2>
<p class="source">{source}</p>
{#if basis}<p class="also">{basis}</p>{/if}
{#if edge.kind === "relation" && edge.anchor}
  <p class="also">Drawn at the lowest detail only so that one of the two is not left alone: here it has no more specific relation. The other "view on" links come at the next step.</p>
{/if}

<h3 class="section-title">Where the podcast says so</h3>
{#each evidence as p (p)}
  <Quote passageId={p} ranges={ranges(p)} sentence={sentenceOf(p)} />
{:else}
  <p class="empty">No supporting passage falls within the current filters.</p>
{/each}

{#if together && togetherInView}
  <p class="also">Also named together in {plural(togetherInView, "passage")}, which need not all say this.
    <button class="linkish" onclick={() => app.selectEdge(together)}>Read them</button></p>
{/if}

<div class="actions">
  <button class="btn" title="What both are connected to, on the map and in a list" onclick={() => app.exploreTogether(a.id, b.id)}>See what they share</button>
</div>

<style>
  h2 { font-size: 22px; font-weight: 600; margin: 4px 0 8px; text-wrap: balance; }
  .verb { color: var(--ink-3); font-weight: 400; font-style: italic; }
  .source { display: inline-block; font-size: 12px; border-radius: 8px; padding: 6px 10px; background: var(--surface-2); color: var(--ink-2); margin: 0; }
  .also { margin: 14px 0 0; font-size: 13px; color: var(--ink-3); }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
</style>
