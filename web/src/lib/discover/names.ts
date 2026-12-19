// Names, portraits and lifetimes of topics, from the archive the app has loaded.
import { lifeLabel } from "../format.ts";
import { app } from "../state.svelte.ts";

export const label = (id: string) => app.idx?.entity.get(id)?.label ?? id;
export const portrait = (id: string) => app.idx?.entity.get(id)?.image?.thumb ?? null;
export const life = (id: string) => lifeLabel(app.idx?.entity.get(id)?.life) ?? "";
export const mentions = (id: string) => app.idx?.entity.get(id)?.mention_count ?? 0;
export const episodeCount = (id: string) => app.idx?.entity.get(id)?.episode_ids.length ?? 0;
/** Opens a topic in the details panel. */
export const open = (id: string) => app.follow(() => app.selectEntity(id));
