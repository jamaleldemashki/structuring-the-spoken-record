// What the open view says about itself, for the row of views above it (Discover.svelte): the kind of
// claim it makes, a summary and how it is computed. The view sets it (ViewHead.svelte), so the claim
// and the info stay in the same place whichever view is open.
import type { Snippet } from "svelte";

export const lensHead = $state<{ claim: string; dot: string; summary: string; info: Snippet | null }>({ claim: "", dot: "", summary: "", info: null });
