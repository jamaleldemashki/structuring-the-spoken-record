<script lang="ts">
  // The reminder card (lib/research/reminder.ts): after every few minutes of exploration it hangs
  // from the Feedback button for a while and invites the participant to say how it is going. It
  // never takes the focus or blocks the page: it can be answered, put off or ignored, and it goes by
  // itself after AUTO_HIDE_MS, which counts only while the pointer and the focus are elsewhere.
  import { answerReminder, dismissReminder, openSurvey, research } from "../lib/research/tracker.svelte.ts";

  const AUTO_HIDE_MS = 25_000;
  const c = $derived(research.config);
  const open = $derived(research.reminder.open && !research.panel);
  const minutes = $derived(research.reminder.minutes);

  let anchor = $state({ top: 66, right: 16, caret: 48 });
  let card = $state<HTMLElement | null>(null);
  function place() {
    const b = document.querySelector("header .feedback")?.getBoundingClientRect();
    if (!b || !b.width) return;
    const right = Math.max(12, Math.round(innerWidth - b.right));
    anchor = { top: Math.round(b.bottom + 12), right, caret: Math.round(innerWidth - right - (b.left + b.width / 2)) };
  }
  $effect(() => { if (open) place(); });

  // Going by itself: held while the participant is reading it (pointer over it or focus inside).
  // The time left is kept while held, so the timer and the hairline run out together.
  let held = $state(false);
  let left = AUTO_HIDE_MS;
  $effect(() => { if (!open) { held = false; left = AUTO_HIDE_MS; } });
  $effect(() => {
    if (!open || held) return;
    const since = performance.now(), t = setTimeout(dismissReminder, left);
    return () => { clearTimeout(t); left = Math.max(0, left - (performance.now() - since)); };
  });
</script>

<svelte:window onkeydown={(e) => { if (e.key === "Escape" && open) dismissReminder(); }} onresize={() => open && place()} />

{#if open}
  <aside class="nudge" aria-labelledby="nudge-title" aria-describedby="nudge-text" bind:this={card}
    style:top="{anchor.top}px" style:right="{anchor.right}px" style:--caret="{anchor.caret}px"
    onpointerenter={() => (held = true)} onpointerleave={() => (held = card?.contains(document.activeElement) ?? false)}
    onfocusin={() => (held = true)} onfocusout={(e) => (held = card?.contains(e.relatedTarget as Node) ?? false)}>
    <span class="spark" aria-hidden="true"></span>
    <div class="words" aria-live="polite">
      <b id="nudge-title">How is your exploration going?</b>
      <p id="nudge-text">You have explored for {minutes} {minutes === 1 ? "minute" : "minutes"}. A few words about what you found or what got in your way help this Master's research.</p>
    </div>
    <button class="close" aria-label="Not now" title="Not now (Esc)" onclick={dismissReminder}>
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
    </button>
    <div class="actions">
      {#if c.feedback.enabled}<button class="btn go" onclick={answerReminder}>Share feedback</button>{/if}
      {#if c.survey.url}<button class="btn ghost" onclick={openSurvey}>Formal evaluation</button>{/if}
      <button class="later" onclick={dismissReminder}>Not now</button>
    </div>
    <span class="clock" class:held aria-hidden="true" style:--life="{AUTO_HIDE_MS}ms"></span>
  </aside>
{/if}

<style>
  /* A compact card hanging from the Feedback button, in its colour, with the same pointer as the
     feedback panel, so it reads as the button speaking. Above the page, never over its centre. */
  .nudge { position: fixed; z-index: 79; box-sizing: border-box; width: min(376px, calc(100vw - 24px)); display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto; gap: 4px 12px; align-items: start; padding: 14px 12px 14px 14px; overflow: visible;
    border-radius: 16px; border: 1px solid color-mix(in srgb, var(--call) 45%, var(--line)); background: var(--surface); color: var(--ink); font-size: 13px;
    box-shadow: 0 1px 2px rgb(0 0 0 / 0.06), 0 18px 44px -14px color-mix(in srgb, var(--call) 45%, rgb(0 0 0 / 0.4));
    transform-origin: calc(100% - var(--caret)) 0; animation: arrive 0.5s var(--spring) both; }
  .nudge::before { content: ""; position: absolute; top: -7px; right: calc(var(--caret) - 6px); width: 12px; height: 12px; background: var(--surface);
    border-left: 1px solid color-mix(in srgb, var(--call) 45%, var(--line)); border-top: 1px solid color-mix(in srgb, var(--call) 45%, var(--line));
    transform: rotate(45deg); border-top-left-radius: 3px; }
  @keyframes arrive { from { opacity: 0; transform: translateY(-10px) scale(0.94); } }
  /* A small light that breathes, the card's one ornament. */
  .spark { width: 10px; height: 10px; margin-top: 4px; border-radius: 50%; background: var(--call);
    box-shadow: 0 0 0 0 color-mix(in srgb, var(--call) 55%, transparent); animation: breathe 2s var(--ease) infinite; }
  @keyframes breathe { 70% { box-shadow: 0 0 0 8px color-mix(in srgb, var(--call) 0%, transparent); } 100% { box-shadow: 0 0 0 0 transparent; } }
  .words { display: grid; gap: 4px; min-width: 0; }
  .words b { font-size: 13.5px; font-weight: 600; text-wrap: balance; }
  .words p { margin: 0; color: var(--ink-2); line-height: 1.45; }
  .close { display: grid; place-items: center; width: 26px; height: 26px; margin: -4px -2px 0 0; border: 0; background: none; color: var(--ink-3); cursor: pointer; border-radius: 8px; }
  .close:hover { background: color-mix(in srgb, var(--ink) 7%, transparent); color: var(--ink); }
  .actions { grid-column: 2 / 4; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 8px; }
  .go { background: var(--call); border-color: var(--call); color: var(--call-on); font-weight: 600; }
  .go:hover { filter: brightness(1.08); }
  .later { margin-left: auto; border: 0; background: none; font: inherit; font-size: 12.5px; color: var(--ink-3); cursor: pointer; padding: 4px 6px; border-radius: 8px; }
  .later:hover { color: var(--ink); text-decoration: underline; text-underline-offset: 3px; }
  /* How long the card stays: a hairline that runs out along its bottom edge, held while read. */
  .clock { position: absolute; left: 16px; right: 16px; bottom: 0; height: 2px; border-radius: 2px; background: color-mix(in srgb, var(--call) 55%, transparent);
    transform-origin: left; animation: life var(--life) linear both; }
  .clock.held { animation-play-state: paused; }
  @keyframes life { to { transform: scaleX(0); } }
  @media (max-width: 760px) {
    .nudge { top: auto !important; right: 12px !important; left: 12px; width: auto; bottom: calc(var(--bottom-room, 0px) + var(--tabs-h, 0px) + 12px); transform-origin: 50% 100%; }
    .nudge::before { display: none; }
  }
  @media (prefers-reduced-motion: reduce) { .nudge, .spark { animation: none; } .clock { display: none; } }
</style>
