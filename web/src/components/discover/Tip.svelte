<script lang="ts">
  import { tip } from "../../lib/discover/tip.svelte.ts";
  // Beside the pointer, kept inside the window: it moves left at the right edge and goes above the
  // pointer at the bottom.
  let w = $state(0), h = $state(0);
  const left = $derived(Math.max(8, Math.min(tip.x + 14, (typeof window === "undefined" ? 1e4 : window.innerWidth) - w - 8)));
  const top = $derived(tip.y + 16 + h > (typeof window === "undefined" ? 1e4 : window.innerHeight) - 8 ? Math.max(8, tip.y - 12 - h) : tip.y + 16);
</script>

{#if tip.title}
  <div class="tip" role="tooltip" bind:clientWidth={w} bind:clientHeight={h} style:left="{left}px" style:top="{top}px">
    <b>{tip.title}</b>{#each tip.lines as line}<span>{line}</span>{/each}
  </div>
{/if}

<style>
  .tip { position: fixed; z-index: 60; pointer-events: none; max-width: 300px; display: grid; gap: 2px; padding: 8px 10px; border-radius: var(--radius-s);
    background: var(--glass); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); border: 1px solid var(--line); box-shadow: var(--shadow-s); font-size: 12.5px; }
  span { color: var(--ink-2); }
</style>
