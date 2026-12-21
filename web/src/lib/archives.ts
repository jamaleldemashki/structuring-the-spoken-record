/**
 * The archives one build of the app serves. The default archive lives in data/, every other one in
 * data/<id>/ and is opened with ?archive=<id>. scripts/sync-data.mjs lists what is there in
 * data/archives.json, so the app offers a switch only to archives it really has.
 */

/** One archive as data/archives.json lists it. `path` is "" for the default archive. */
export interface Archive {
  path: string;
  id: string;
  title: string;
  subtitle?: string;
  episodes?: number;
}

const ARCHIVE_ID = /^[a-z0-9][a-z0-9-]{0,63}$/;

/** The archive a page address asks for: its folder under data/, or "" for the default archive. */
export function archivePath(search: string): string {
  const id = new URLSearchParams(search).get("archive");
  return id && ARCHIVE_ID.test(id) ? id : "";
}

/** The archives other than the open one, in the order of the list. */
export function otherArchives(list: Archive[], current: string): Archive[] {
  return list.filter((a) => a.path !== current);
}

/** The address that opens an archive on its home page. Other parameters of the address stay. */
export function archiveHref(archive: Archive, search: string): string {
  const params = new URLSearchParams(search);
  if (archive.path) params.set("archive", archive.path);
  else params.delete("archive");
  const query = params.toString();
  return `./${query ? `?${query}` : ""}#/`;
}

/** Reads data/archives.json. Without it, or with a list that is not one, there is nothing to switch to. */
export function readArchives(value: unknown): Archive[] {
  const list = (value as { archives?: unknown } | null)?.archives;
  if (!Array.isArray(list)) return [];
  return list.filter((a): a is Archive =>
    !!a && typeof a === "object" && typeof a.path === "string" && (a.path === "" || ARCHIVE_ID.test(a.path)) &&
    typeof a.title === "string" && a.title.trim() !== "" && typeof a.id === "string");
}

export async function loadArchives(): Promise<Archive[]> {
  try {
    const response = await fetch("./data/archives.json");
    return response.ok ? readArchives(await response.json()) : [];
  } catch {
    return [];
  }
}
