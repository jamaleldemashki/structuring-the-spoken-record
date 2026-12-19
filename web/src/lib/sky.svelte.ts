// What the home page's sky and the map share for the passage between them.
//
// The sky lies under every page, so on the way to the map its topics can glide to the places they
// have on the map, and the map then takes over where they stand; on the way back the map fades and
// the sky's topics glide home from the map's places. This is the first prototype's one scene, kept
// with two drawings: the light sky and the full map.

import type { Edge } from "./types.ts";

/** What the home page lights up in the sky: topics matching the typed text, or the card pointed at.
 *  beckon: the way into the map is pointed at or focused, and the sky leans a little closer.
 *  genesis: the map was entered from the home page (enterMap), so the passage is the longer one in
 *  which words turn into the map (Genesis.svelte); other ways in take the short glide. */
export const sky = $state({ lit: [] as string[], pointed: null as string | null, beckon: false, genesis: false });

export type Place = { x: number; y: number; r: number };

/** Where on the home page the way in was taken, so the page recedes from there (App.svelte, leave). */
export const entry: { from: DOMRect | null } = { from: null };

/**
 * Every way from the home page into the map goes through here: the entrance, a card, a topic, a
 * question, a name picked in the search field. go is the ordinary navigation (an exploration, a
 * connection, the whole map with a period); it runs unchanged, so the map opens on what was asked
 * for, and the passage (Genesis.svelte) is played on the way there, starting from that. A second
 * press while on the way changes nothing. from: the element pressed, which shows it was taken.
 */
export function enterMap(go: () => void, from?: Element | null) {
  if (sky.genesis) return;
  sky.genesis = true;
  entry.from = from?.getBoundingClientRect() ?? null;
  from?.classList.add("going");
  go();
}

/** Where each topic stands on the map, in window coordinates. Set by the map while it is made;
 *  null when it is not, or when it shows something that has no such places (the 3D view).
 *  links: the links the map draws now, between the items it shows. */
export const mapPlaces: { get: (() => Map<string, Place> | null) | null; links: (() => Edge[]) | null } = { get: null, links: null };

/** How long the topics take to reach their places, and when the map takes over from them. lead:
 *  on the way to the map the page recedes and the sky comes forward before the topics set off. */
export const PASSAGE = { lead: 120, glide: 900, spread: 140, mapIn: 620, mapFade: 360, back: 260 } as const;
