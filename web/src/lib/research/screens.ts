// Which screen is on view, named by the app's own view ids and modes, so the same code serves any
// corpus. The exploration environments are told apart where the evaluation asks about them
// separately: the whole map, an exploration, a connection, the 3D view, each Discover view.

import type { Screen } from "./schema.ts";

/** The parts of the app state that decide the screen (state.svelte.ts). */
export interface ScreenState {
  view: string;
  mode: string;
  path: unknown | null;
  selectionKind: string | null;
  threeD: boolean;
  lens: string;
  hasQuery: boolean;
}

export function screenOf(s: ScreenState): Screen {
  switch (s.view) {
    case "explore": {
      const sub = s.path || s.selectionKind === "nopath" ? "connection" : s.mode === "focused" ? "exploration" : "whole";
      return { screen: "map", mode: s.threeD ? `${sub}-3d` : sub };
    }
    case "discover": return { screen: "discover", mode: s.lens };
    case "results": return { screen: "results", mode: s.hasQuery ? null : "empty" };
    default: return { screen: s.view, mode: null };
  }
}

export const screenKey = (s: Screen) => (s.mode ? `${s.screen}/${s.mode}` : s.screen);
