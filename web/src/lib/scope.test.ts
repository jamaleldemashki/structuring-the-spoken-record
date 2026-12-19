import { test } from "node:test";
import assert from "node:assert/strict";
import { leavingPage } from "./scope.ts";

const open = { filtersOpen: true, connectOpen: true, full: true };

test("staying on a page closes nothing", () => {
  assert.deepEqual(leavingPage("explore", "explore", open), {});
});

test("leaving the map closes its connection box and full view", () => {
  assert.deepEqual(leavingPage("explore", "timeline", open), { connectOpen: false, full: false });
});

test("the filter panel stays where filters change the page and closes elsewhere", () => {
  assert.deepEqual(leavingPage("explore", "results", { filtersOpen: true, connectOpen: false, full: false }), {});
  assert.deepEqual(leavingPage("timeline", "episodes", { filtersOpen: true, connectOpen: false, full: false }), { filtersOpen: false });
  assert.deepEqual(leavingPage("explore", "start", { filtersOpen: true, connectOpen: false, full: false }), { filtersOpen: false });
});
