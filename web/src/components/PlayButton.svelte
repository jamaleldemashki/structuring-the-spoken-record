<script lang="ts">
  // The play button of a passage, the same wherever a passage is shown (the quote, the transcript).
  // After Apple Podcasts: while this passage plays, the triangle becomes moving level bars on the
  // accent colour, and pointing at it shows a pause sign. A click then pauses; the next click goes
  // on where it stopped, or starts again from the beginning if the passage had played to its end.
  import { app } from "../lib/state.svelte.ts";
  import { player } from "../lib/player.svelte.ts";
  import { formatTime } from "../lib/format.ts";

  let { id, start, title }: { id: string; start: number | null; title?: string } = $props();

  const mine = $derived(player.passageId === id);
  const playing = $derived(mine && !player.paused);
  const time = $derived(start === null ? "" : formatTime(start));
  const label = $derived(playing ? "Pause" : mine && player.stopsAtEnd ? "Go on listening" : time ? `Listen from ${time}` : "Listen");

  function click() {
    if (playing) player.pause();
    // Paused inside the passage: go on from there. Played to its end (or never started): from the start.
    else if (mine && player.stopsAtEnd) player.toggle();
    else app.playPassage(id);
  }
</script>

<button class="play" class:on={playing} aria-pressed={playing} aria-label={label} title={playing ? "Pause" : (title ?? label)} onclick={click}>
  {#if playing}<span class="eq" aria-hidden="true"><i></i><i></i><i></i><i></i></span>{/if}{time}
</button>
