<script lang="ts">
  // The mark of every way into the map: three stars in the colours of the first three kinds of topic,
  // joined as on the map. In a button that is pointed at or focused, its threads light up, the stars
  // grow one after another, and two more stars keep joining and leaving, each tied to two of the
  // three, on cycles of different length so the figure never repeats in step. idle: now and then a
  // spark travels the threads at rest, as on the relations of the home page's sky (only there; on a
  // small button a moving dot would be noise). A button with the class going (pressed on the way to
  // the map) opens the figure towards the viewer.
  import { app } from "../lib/state.svelte.ts";
  import { allTypes, typeVar } from "../lib/entityStyle.ts";

  let { size = 40, idle = false }: { size?: number; idle?: boolean } = $props();

  // People first when the archive is about people (as the home page lists them), then the others.
  const colours = $derived.by(() => {
    const lead = app.ds?.site.lifespan_type;
    const types = allTypes().filter((t) => t.visibleByDefault).sort((a, b) => Number(b.type === lead) - Number(a.type === lead));
    return [0, 1, 2].map((i) => (types[i] ? typeVar(types[i].type) : "var(--accent)"));
  });
  const STARS: [number, number][] = [[6, 16], [20, 7], [34, 15]];
  const buds = $derived([
    { x: 14, y: 22, r: 2, from: [STARS[0], STARS[1]], colour: colours[1], cycle: 2.6, delay: 0 },
    { x: 29, y: 2.5, r: 1.9, from: [STARS[1], STARS[2]], colour: colours[0], cycle: 3.2, delay: 0.7 },
  ]);
</script>

<svg class="mark" width={size} height={(size * 24) / 40} viewBox="0 0 40 24" aria-hidden="true">
  <path class="thread" d="M6 16 L20 7 L34 15" pathLength="1" />
  <path class="thread lit" d="M6 16 L20 7 L34 15" pathLength="1" />
  <g class="buds">
    {#each buds as b}
      <g style:--cycle="{b.cycle}s" style:--delay="{b.delay}s">
        {#each b.from as [fx, fy]}<path class="sprout" d="M{fx} {fy} L{b.x} {b.y}" pathLength="1" />{/each}
        <circle class="bud" cx={b.x} cy={b.y} r={b.r} fill={b.colour} />
      </g>
    {/each}
  </g>
  {#each [3, 2.6, 2.2] as r, i}<circle class="star" style:--d="{i * 60}ms" cx={STARS[i][0]} cy={STARS[i][1]} {r} fill={colours[i]} />{/each}
  {#if idle}<circle class="pulse" r="1.4" />{/if}
</svg>

<style>
  .mark { flex: none; overflow: visible; transition: transform var(--slow) var(--ease); }
  .thread { fill: none; stroke: var(--ink-3); stroke-width: 1; stroke-linecap: round; opacity: 0.7; }
  .thread.lit { stroke: var(--hue-1); stroke-width: 1.4; opacity: 1; stroke-dasharray: 1; stroke-dashoffset: 1; transition: stroke-dashoffset var(--slow) var(--ease); }
  .star { transform-box: fill-box; transform-origin: center; transition: transform var(--base) var(--ease) var(--d); }
  .pulse { fill: var(--hue-1); offset-path: path("M6 16 L20 7 L34 15"); offset-rotate: 0deg; opacity: 0; animation: travel 5s var(--ease) 2.4s infinite; }
  @keyframes travel { 0% { offset-distance: 0%; opacity: 0; } 4% { opacity: 1; } 30% { opacity: 1; } 36% { offset-distance: 100%; opacity: 0; } 100% { offset-distance: 100%; opacity: 0; } }
  /* The passing stars: a thread grows from each of two stars, the new one appears where they meet,
     stays a moment and fades. Paused and faded out when the pointer leaves; under reduced motion they
     simply stand there while pointed at (the drawn state is their resting state). */
  .buds { opacity: 0; transition: opacity var(--base) var(--ease); }
  .sprout { fill: none; stroke: var(--hue-1); stroke-width: 1.1; stroke-linecap: round; stroke-dasharray: 1; stroke-dashoffset: 0; opacity: 0.75;
    animation: sprout var(--cycle) var(--ease) var(--delay) infinite both paused; }
  .bud { transform-box: fill-box; transform-origin: center; animation: bud var(--cycle) var(--ease) var(--delay) infinite both paused; }
  @keyframes sprout { 0% { stroke-dashoffset: 1; opacity: 0.75; } 30% { stroke-dashoffset: 0; } 72% { opacity: 0.75; } 88%, 100% { stroke-dashoffset: 0; opacity: 0; } }
  @keyframes bud { 0%, 24% { transform: scale(0); opacity: 0; } 36% { transform: scale(1.3); opacity: 1; } 44%, 72% { transform: scale(1); opacity: 1; } 88%, 100% { transform: scale(0.5); opacity: 0; } }
  :global(:is(button, a):is(:hover, :focus-visible)) > .mark .thread.lit, :global(.going) > .mark .thread.lit { stroke-dashoffset: 0; }
  :global(:is(button, a):is(:hover, :focus-visible)) > .mark .star { transform: scale(1.25); }
  :global(:is(button, a):is(:hover, :focus-visible)) > .mark .buds { opacity: 1; }
  :global(:is(button, a):is(:hover, :focus-visible)) > .mark :is(.sprout, .bud) { animation-play-state: running; }
  :global(.going) > .mark { transform: scale(1.35); }
  :global(.going) > .mark .star { transform: scale(1.6); }
  /* On a filled button the threads take the button's text colour. */
  :global(.btn:not(.ghost)) > .mark .thread { stroke: currentColor; opacity: 0.55; }
  :global(.btn:not(.ghost)) > .mark :is(.thread.lit, .sprout) { stroke: currentColor; }
</style>
