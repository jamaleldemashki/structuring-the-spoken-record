<script lang="ts">
  // The method behind a view, one click away instead of on the screen.
  // The text opens in the page's top layer (moved to <body>), so no bar or stage around the button
  // can cut it off or cover it, and it is placed against the window: under the button, or above it
  // when there is more room there, never past an edge, and as tall as the room allows.
  import type { Snippet } from "svelte";
  import { pop } from "../../lib/motion.ts";
  let { label = "How this is computed", children }: { label?: string; children: Snippet } = $props();
  let open = $state(false);
  let button: HTMLButtonElement;
  let box = $state<HTMLElement>();
  let place = $state({ left: 0, top: 0, width: 440, maxHeight: 400, above: false });
  const MARGIN = 12, GAP = 6;

  function measure() {
    if (!button) return;
    const b = button.getBoundingClientRect(), vw = window.innerWidth, vh = window.innerHeight;
    const width = Math.min(440, vw - 2 * MARGIN);
    const left = Math.max(MARGIN, Math.min(b.right - width, vw - width - MARGIN));
    const below = vh - b.bottom - GAP - MARGIN, aboveRoom = b.top - GAP - MARGIN;
    const natural = box?.scrollHeight ?? 400;
    const above = natural > below && aboveRoom > below;
    const maxHeight = Math.max(120, above ? aboveRoom : below);
    const top = above ? Math.max(MARGIN, b.top - GAP - Math.min(natural, maxHeight)) : b.bottom + GAP;
    place = { left, top, width, maxHeight, above };
  }
  $effect(() => {
    if (!open) return;
    measure();
    // Once the text is in, its height is known: place it again.
    requestAnimationFrame(measure);
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => { window.removeEventListener("resize", measure); window.removeEventListener("scroll", measure, true); };
  });
  function toBody(node: HTMLElement) { document.body.appendChild(node); return { destroy: () => node.remove() }; }
  function away(ev: PointerEvent) {
    const t = ev.target as Node;
    if (open && !button.contains(t) && !box?.contains(t)) open = false;
  }
</script>

<svelte:window onpointerdown={away} onkeydown={(e) => { if (e.key === "Escape" && open) { open = false; button.focus(); } }} />
<span class="info">
  <button bind:this={button} class="btn quiet icon" aria-expanded={open} aria-label={label} title={label} onclick={() => (open = !open)}>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 11v6M12 7.5v.01" /></svg>
  </button>
</span>
{#if open}
  <div class="pop" use:toBody bind:this={box} role="dialog" aria-label={label} transition:pop
    style:left="{place.left}px" style:top="{place.top}px" style:width="{place.width}px" style:max-height="{place.maxHeight}px">
    {@render children()}
  </div>
{/if}

<style>
  .info { position: relative; display: inline-flex; }
  .pop { position: fixed; z-index: 70; overflow: auto; padding: 14px 18px; overscroll-behavior: contain;
    background: var(--glass); backdrop-filter: blur(16px) saturate(1.2); -webkit-backdrop-filter: blur(16px) saturate(1.2); border: 1px solid var(--line); border-radius: var(--radius); box-shadow: var(--shadow);
    font-size: 13px; line-height: 1.5; color: var(--ink-2); }
  .pop :global(h4) { margin: 12px 0 3px; font-family: var(--font-read); font-size: 14px; font-weight: 600; color: var(--ink); }
  .pop :global(h4:first-child) { margin-top: 0; }
  .pop :global(p) { margin: 0 0 8px; }
  .pop :global(table) { border-collapse: collapse; font-size: 12px; width: 100%; }
  .pop :global(td), .pop :global(th) { text-align: left; padding: 3px 6px 3px 0; border-top: 1px solid var(--line); vertical-align: top; }
</style>
