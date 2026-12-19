<script lang="ts">
  // The research panel: contextual feedback and the link to the formal evaluation (questionnaire).
  // It opens only when asked, never by itself, and does not block the page:
  // the participant can keep exploring with it open, and what they write is tied to the screen
  // they are on when they send it. It shows only what the deployment's research configuration
  // switches on (lib/research/config.ts); with none, the app has no trace of it.
  import { FEEDBACK_KINDS, type FeedbackKind } from "../lib/research/schema.ts";
  import { currentScreen, openSurvey, research, submitFeedback } from "../lib/research/tracker.svelte.ts";

  const c = $derived(research.config);
  type Tab = "feedback" | "survey";
  const tabs = $derived(([["feedback", "Share feedback", "Feedback"], ["survey", "Formal evaluation", "Evaluation"]] as const)
    .filter(([id]) => (id === "feedback" ? c.feedback.enabled : !!c.survey.url)));
  let tab = $state<Tab>("feedback");
  $effect(() => { if (tabs.length && !tabs.some(([id]) => id === tab)) tab = tabs[0][0]; });

  const KIND_LABEL: Record<FeedbackKind, string> = {
    positive: "Something worked well", discovery: "I discovered something", difficulty: "Hard to use or to understand",
    technical: "Something broke or was slow", suggestion: "An idea",
  };
  let kinds = $state<FeedbackKind[]>([]);
  let rating = $state<number | null>(null);
  let text = $state("");
  let status = $state<"" | "sending" | "sent" | "kept" | "invalid">("");
  const screen = $derived(currentScreen());
  const where = $derived([screen.screen, screen.mode].filter(Boolean).join(" · ").replaceAll("-", " "));

  function toggle(k: FeedbackKind) { kinds = kinds.includes(k) ? kinds.filter((x) => x !== k) : [...kinds, k]; status = ""; }
  async function send() {
    status = "sending";
    status = await submitFeedback({ kinds, rating, text });
    if (status !== "invalid") { kinds = []; rating = null; text = ""; }
  }

  // The panel hangs from the Feedback button: right edges aligned, a small pointer at the button's
  // centre, and never taller than the room below it (it scrolls inside instead).
  let anchor = $state({ top: 66, right: 16, caret: 48 });
  function place() {
    const b = document.querySelector("header .feedback")?.getBoundingClientRect();
    if (!b) return;
    const right = Math.max(12, Math.round(innerWidth - b.right));
    anchor = { top: Math.round(b.bottom + 10), right, caret: Math.round(innerWidth - right - (b.left + b.width / 2)) };
  }
  $effect(() => { if (research.panel) place(); });
</script>

<svelte:window onkeydown={(e) => { if (e.key === "Escape" && research.panel) research.panel = false; }} onresize={() => research.panel && place()} />

{#if research.panel}
  <div class="research" role="dialog" aria-label="Research feedback" aria-modal="false" style:top="{anchor.top}px" style:right="{anchor.right}px" style:--caret="{anchor.caret}px" style:--top-gap="{anchor.top}px">
  <div class="body">
    <div class="top">
      {#if tabs.length > 1}
        <div class="tabs" role="tablist">
          {#each tabs as [id, label, short]}<button role="tab" aria-selected={tab === id} aria-label={label} onclick={() => (tab = id)}><span class="long">{label}</span><span class="short">{short}</span></button>{/each}
        </div>
      {:else if tabs.length}<b class="only">{tabs[0][1]}</b>{/if}
      <button class="close" aria-label="Close" title="Close (Esc)" onclick={() => (research.panel = false)}><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg></button>
    </div>

    {#if tab === "feedback" && c.feedback.enabled}
      <p class="about">About this screen: <b>{where}</b></p>
      <fieldset class="kinds">
        <legend>What is it about? <span>Optional, one or more</span></legend>
        {#each FEEDBACK_KINDS as k}<button class="chip" aria-pressed={kinds.includes(k)} onclick={() => toggle(k)}>{KIND_LABEL[k]}</button>{/each}
      </fieldset>
      {#if c.feedback.ratings}
        <fieldset class="rating">
          <legend>How useful is this screen for what you are doing? <span>Optional</span></legend>
          <div class="scale">
            <span class="end">not useful</span>
            {#each [1, 2, 3, 4, 5] as n}<button aria-pressed={rating === n} aria-label="{n} of 5" onclick={() => { rating = rating === n ? null : n; status = ""; }}>{n}</button>{/each}
            <span class="end">very useful</span>
          </div>
        </fieldset>
      {/if}
      <label class="text"><span>Tell us more <span>Optional</span></span>
        <textarea rows="4" maxlength="4000" bind:value={text} oninput={() => (status = "")} placeholder="What you were trying to do, what you noticed, what you found"></textarea></label>
      {#if c.feedback.privacy}<p class="privacy"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></svg>{c.feedback.privacy}</p>{/if}
      <div class="actions">
        <span class="note" aria-live="polite">
          {#if status === "sent"}Thank you, it was sent. You can send more at any time.
          {:else if status === "kept"}Saved on this device; it will be sent when the connection is back.
          {:else if status === "invalid"}Choose a topic, a rating or write something first.{/if}
        </span>
        <button class="btn" disabled={status === "sending" || (!kinds.length && rating === null && !text.trim())} onclick={send}>Send</button>
      </div>
    {:else if tab === "survey" && c.survey.url}
      <p>{c.survey.intro || "The formal evaluation is a questionnaire about your experience with this tool."}</p>
      {#if c.survey.points.length}<ul class="points">{#each c.survey.points as point}<li>{point}</li>{/each}</ul>{/if}
      <div class="actions"><span class="note">Opens in a new tab; this page stays where it is.</span><button class="btn" onclick={openSurvey}>Open the questionnaire</button></div>
    {/if}
  </div>
  </div>
{/if}

<style>
  /* A glass card under the header's right end; the page behind stays usable. */
  /* A card hanging from the Feedback button, above everything else; the page behind stays usable.
     One column that can shrink (minmax(0, 1fr)), so no content can widen the card and get cut off. */
  .research { position: fixed; z-index: 80; box-sizing: border-box; width: min(420px, calc(100vw - 24px)); display: flex; font-size: 13px;
    max-height: calc(100vh - 16px - var(--top-gap, 80px)); max-height: calc(100dvh - 16px - var(--top-gap, 80px));
    border-radius: 18px; border: 1px solid var(--line); background: var(--surface);
    box-shadow: 0 1px 2px rgb(0 0 0 / 0.06), 0 18px 48px -12px rgb(0 0 0 / 0.28), 0 0 0 1px color-mix(in srgb, var(--ink) 4%, transparent);
    transform-origin: calc(100% - var(--caret)) 0; animation: drop 0.22s var(--ease) both; }
  .body { flex: 1; min-width: 0; overflow-x: hidden; overflow-y: auto; overscroll-behavior: contain; border-radius: inherit;
    display: grid; grid-template-columns: minmax(0, 1fr); align-content: start; gap: 14px; padding: 12px 16px 16px; }
  /* The pointer to the button. */
  .research::before { content: ""; position: absolute; top: -7px; right: calc(var(--caret) - 6px); width: 12px; height: 12px;
    background: var(--surface); border-left: 1px solid var(--line); border-top: 1px solid var(--line); transform: rotate(45deg); border-top-left-radius: 3px; }
  @keyframes drop { from { opacity: 0; transform: translateY(-6px) scale(0.98); } }
  .top { display: flex; align-items: center; gap: 8px; min-width: 0; }
  /* The tabs as one segmented control with equal parts. */
  .tabs { display: flex; flex: 1; min-width: 0; gap: 2px; padding: 3px; border-radius: 12px; background: color-mix(in srgb, var(--ink) 5%, transparent); }
  .tabs button { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; border: 0; background: none; padding: 6px 8px;
    border-radius: 9px; font: inherit; font-size: 12.5px; color: var(--ink-2); cursor: pointer; transition: background-color var(--quick), color var(--quick); }
  .tabs button:hover { color: var(--ink); }
  .tabs button[aria-selected="true"] { background: var(--surface); color: var(--ink); font-weight: 600; box-shadow: 0 1px 3px rgb(0 0 0 / 0.12); }
  .only { flex: 1; font-size: 13px; }
  .tabs .short { display: none; }
  .close { flex: none; display: grid; place-items: center; width: 30px; height: 30px; border: 0; background: none; color: var(--ink-3); cursor: pointer; border-radius: 9px; }
  .close:hover { background: var(--soft, var(--surface-2)); color: var(--ink); }
  p { margin: 0; color: var(--ink-2); line-height: 1.5; }
  .about b { color: var(--ink); font-weight: 600; text-transform: capitalize; }
  fieldset { border: 0; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: 6px; }
  legend, .text > span { font-size: 12px; font-weight: 600; color: var(--ink); margin-bottom: 6px; padding: 0; }
  legend span, .text > span span { font-weight: 400; color: var(--ink-3); margin-left: 4px; }
  .chip { border: 1px solid var(--line); background: none; border-radius: 999px; padding: 4px 10px; font: inherit; font-size: 12px; color: var(--ink-2); cursor: pointer; }
  .chip[aria-pressed="true"] { border-color: color-mix(in srgb, var(--hue-1) 60%, transparent); background: color-mix(in srgb, var(--hue-1) 12%, transparent); color: var(--ink); }
  .scale { display: flex; align-items: center; gap: 4px; width: 100%; min-width: 0; }
  .scale button { flex: 0 1 30px; min-width: 24px; width: 30px; height: 28px; border: 1px solid var(--line); background: none; border-radius: 8px; font: inherit; font-size: 12px; cursor: pointer; color: var(--ink-2); }
  .scale button[aria-pressed="true"] { background: var(--ink); color: var(--surface); border-color: var(--ink); }
  .end { font-size: 11px; color: var(--ink-3); }
  .end:first-child { margin-right: 4px; } .end:last-child { margin-left: 4px; }
  .text { display: grid; }
  textarea { width: 100%; box-sizing: border-box; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); color: var(--ink); font: inherit; font-size: 13px; padding: 8px 10px; resize: vertical; }
  textarea:focus { outline: 2px solid color-mix(in srgb, var(--hue-1) 50%, transparent); outline-offset: 0; }
  .actions { display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
  .privacy { display: flex; gap: 7px; align-items: flex-start; font-size: 11.5px; line-height: 1.45; color: var(--ink-3); margin-top: -6px; }
  .privacy svg { flex: none; margin-top: 2px; }
  .points { margin: 0; padding: 0; list-style: none; display: grid; gap: 7px; }
  .points li { position: relative; padding-left: 16px; color: var(--ink-2); line-height: 1.45; }
  .points li::before { content: ""; position: absolute; left: 3px; top: 0.58em; width: 5px; height: 5px; border-radius: 50%; background: var(--hue-1); }
  .note { flex: 1; font-size: 12px; color: var(--ink-3); }
  @media (max-width: 760px) {
    .research { top: auto !important; right: 12px !important; bottom: calc(var(--bottom-room, 0px) + 12px); left: 12px; width: auto; max-height: 75dvh; transform-origin: 50% 100%; }
    .research::before { display: none; }
    .tabs .long { display: none; } .tabs .short { display: inline; }
  }
  @media (prefers-reduced-motion: reduce) { .research { animation: none; } }
</style>
