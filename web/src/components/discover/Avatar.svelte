<script lang="ts">
  // A person in a list, as the prototype shows them: a small portrait, or their initial.
  import { label, portrait } from "../../lib/discover/names.ts";
  let { id, color = "var(--hue-1)" }: { id: string; color?: string } = $props();
  const src = $derived(portrait(id));
</script>

{#if src}<img class="av" {src} alt="" />{:else}<b class="av ini" style:background={color}>{label(id)[0]}</b>{/if}

<style>
  .av { width: 28px; height: 28px; border-radius: 50%; object-fit: cover; object-position: top; flex: none; }
  .ini { display: grid; place-items: center; color: #fff; font-size: 12px; font-weight: 600; }
</style>
