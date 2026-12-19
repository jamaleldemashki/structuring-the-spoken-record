<script lang="ts">
  // The passages behind a result, with the topics it is about marked, a few at a time.
  import { app } from "../../lib/state.svelte.ts";
  import Quote from "../Quote.svelte";
  let { passages, mark = [], first = 3, span = null }: { passages: string[]; mark?: string[]; first?: number;
    span?: { passage: string; start: number; end: number } | null } = $props();
  let shown = $state(0);
  $effect(() => { void passages; shown = first; });
  const known = $derived(passages.filter((p) => app.idx!.passage.has(p)));
  function ranges(pid: string) {
    if (span && span.passage === pid) return [{ start: span.start, end: span.end }];
    const out: { start: number; end: number }[] = [];
    for (const id of mark) for (const o of app.idx!.entity.get(id)?.occurrences ?? []) if (o.passage_id === pid) out.push({ start: o.start, end: o.end });
    return out.sort((a, b) => a.start - b.start);
  }
</script>

{#each known.slice(0, shown || first) as pid (pid)}<Quote passageId={pid} ranges={ranges(pid)} />{/each}
{#if known.length > (shown || first)}
  <button class="btn quiet" onclick={() => (shown = (shown || first) + 5)}>More passages · {known.length - (shown || first)}</button>
{/if}
