// Vite turns an import ending in "?url" into the address of the file in the build.
declare module "*?url" {
  const url: string;
  export default url;
}

/** The build identity (vite.config.ts): commit, a mark for uncommitted changes, and the day. */
declare const __BUILD__: string;
