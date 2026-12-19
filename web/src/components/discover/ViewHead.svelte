<script lang="ts">
  // The bar of a view: its title, then its controls, on one line where the window allows. What the
  // view claims and how it is computed are said in the row of views above (Discover.svelte).
  import type { Snippet } from "svelte";
  import { lensHead } from "../../lib/discover/head.svelte.ts";
  let { title, summary, claim, dot = "var(--ink-2)", info, children }:
    { title: string; summary: string; claim: string; dot?: string; info?: Snippet; children?: Snippet } = $props();
  $effect.pre(() => { lensHead.claim = claim; lensHead.dot = dot; lensHead.summary = summary; lensHead.info = info ?? null; });
</script>

<div class="lens-bar">
  <h1>{title}</h1>
  {@render children?.()}
</div>

<style>
  /* The title anchors the bar: the serif, at the size of a section heading, not of a page. */
  h1 { font-family: var(--font-read); font-size: 19px; font-weight: 600; margin: 0 6px 0 0; white-space: nowrap; letter-spacing: -0.01em; color: var(--ink); }
  @media (max-width: 900px) { h1 { flex-basis: 100%; font-size: 21px; } }
</style>
