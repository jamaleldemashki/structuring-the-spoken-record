<script lang="ts">
  // The prototype's grip between a view and its side panel: drag it to resize the panel, click its
  // button to fold the panel away. Both are remembered per view. It sets the width and the fold on
  // the body it sits in, so each view only places it.
  let { name, empty = false }: { name: string; empty?: boolean } = $props();
  const store = { get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* private window */ } } };
  let el: HTMLDivElement;
  let closed = $state(false), dragging = $state(false);
  const body = () => el.parentElement as HTMLElement;
  $effect(() => {
    closed = store.get("closed-" + name) === "1";
    const w = store.get("side-" + name); if (w) body().style.setProperty("--side-w", w);
  });
  $effect(() => { body().classList.toggle("closed", closed); });
  // As in the prototype, a panel with nothing to say steps aside and the picture takes its room.
  $effect(() => { body().classList.toggle("empty", empty); });
  function fold(ev: MouseEvent) { ev.stopPropagation(); closed = !closed; store.set("closed-" + name, closed ? "1" : ""); }
  function down(ev: PointerEvent) {
    if ((ev.target as HTMLElement).closest("button") || closed) return;
    el.setPointerCapture(ev.pointerId); dragging = true;
    const b = body(), right = b.getBoundingClientRect().right;
    const move = (e: PointerEvent) => b.style.setProperty("--side-w", Math.round(Math.max(280, Math.min(b.clientWidth * 0.55, right - e.clientX - 6))) + "px");
    const up = () => { dragging = false; el.removeEventListener("pointermove", move); store.set("side-" + name, b.style.getPropertyValue("--side-w")); };
    el.addEventListener("pointermove", move); el.addEventListener("pointerup", up, { once: true });
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="grip" class:drag={dragging} bind:this={el} onpointerdown={down}>
  <button type="button" aria-label={closed ? "Show the side panel" : "Hide the side panel"} onclick={fold}>{closed ? "‹" : "›"}</button>
</div>

<style>
  .grip { position: relative; cursor: col-resize; touch-action: none; }
  .grip::before { content: ""; position: absolute; left: 5px; top: 18px; bottom: 18px; width: 2px; border-radius: 1px; background: var(--line); opacity: 0; transition: opacity 0.2s; }
  .grip:hover::before, .grip.drag::before { opacity: 1; }
  button { position: absolute; top: 12px; left: -7px; width: 26px; height: 26px; border-radius: 50%; border: 1px solid var(--line); background: var(--surface); color: var(--ink-2); font-size: 13px; line-height: 1; padding: 0; box-shadow: var(--shadow-s); z-index: 3; opacity: 0.85; cursor: pointer; }
  button:hover { opacity: 1; color: var(--ink); }
  @media (max-width: 900px) { .grip { display: none; } }
</style>
