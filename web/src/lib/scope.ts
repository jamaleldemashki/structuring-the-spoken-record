// How long each part of the state lives. Every page change goes through these rules, so nothing
// that belongs to one page or one exploration stays on screen after it.
//
//   preference  kept until the user changes it, across pages and visits: theme, graph settings,
//               2D or 3D, which types are drawn.
//   session     one exploration: what is selected, the trail, a connection, a search, the episodes
//               picked, what plays. It follows the user from page to page, and going home ends it.
//   page        a part of one page: the connection box, the full view of the map, the filter
//               panel where filters do nothing, what is pointed at. It closes when the page changes.
import type { View } from "./state.svelte.ts";

export interface PageUi { filtersOpen: boolean; connectOpen: boolean; full: boolean }

/** Pages whose content the filters change. */
export const FILTERABLE: ReadonlySet<View> = new Set<View>(["explore", "results", "timeline"]);

/** What closes when the page changes from `from` to `to`. Nothing closes when the page stays. */
export function leavingPage(from: View, to: View, ui: PageUi): Partial<PageUi> {
  if (from === to) return {};
  const patch: Partial<PageUi> = {};
  // The connection box and the full view belong to the map.
  if (ui.connectOpen) patch.connectOpen = false;
  if (ui.full) patch.full = false;
  if (ui.filtersOpen && !FILTERABLE.has(to)) patch.filtersOpen = false;
  return patch;
}
