import test from "node:test";
import assert from "node:assert/strict";
import { aimAt, clampView, episodeNumber, indexAt, MIN_SPAN, panBy, reveal, stepMentioned, yearTicks, zoomAt } from "./episodeStrip.ts";

test("the window stays inside the archive and never narrower than the minimum", () => {
  assert.deepEqual(clampView({ lo: -5, span: 300 }, 251), { lo: 0, span: 251 });
  assert.deepEqual(clampView({ lo: 250, span: 2 }, 251), { lo: 251 - MIN_SPAN, span: MIN_SPAN });
  assert.deepEqual(clampView({ lo: 0, span: 2 }, 5), { lo: 0, span: 5 });
});

test("zooming keeps the episode under the pointer in place", () => {
  const v = zoomAt({ lo: 0, span: 200 }, 200, 4, 0.25);
  assert.equal(v.span, 50);
  assert.equal(v.lo + 0.25 * v.span, 50);
  const back = zoomAt(v, 200, 1 / 100, 0.5);
  assert.deepEqual(back, { lo: 0, span: 200 });
});

test("panning and revealing move the window as little as needed", () => {
  assert.deepEqual(panBy({ lo: 10, span: 20 }, 100, 500), { lo: 80, span: 20 });
  assert.deepEqual(reveal({ lo: 10, span: 20 }, 100, 15), { lo: 10, span: 20 });
  assert.deepEqual(reveal({ lo: 10, span: 20 }, 100, 60), { lo: 50.5, span: 20 });
});

test("the pointer finds the bar under it, or the nearest episode with passages within reach", () => {
  const counts = [0, 0, 0, 3, 0, 0, 0, 0, 0, 0];
  const v = { lo: 0, span: 10 };
  assert.equal(indexAt(v, 100, 35, 10), 3);
  assert.equal(aimAt(v, 100, 35, counts, 6), 3);
  assert.equal(aimAt(v, 100, 44, counts, 10), 3);
  assert.equal(aimAt(v, 100, 80, counts, 10), null);
});

test("the keys step between episodes with passages", () => {
  const counts = [0, 2, 0, 0, 1, 0];
  assert.equal(stepMentioned(counts, null, 1), 1);
  assert.equal(stepMentioned(counts, 1, 1), 4);
  assert.equal(stepMentioned(counts, 4, 1), 4);
  assert.equal(stepMentioned(counts, null, -1), 4);
});

test("year labels mark each new year in view and do not crowd", () => {
  const dates = ["2010-01-01", "2010-05-01", "2011-01-01", "2011-02-01", "2012-01-01", null];
  assert.deepEqual(yearTicks(dates, { lo: 0, span: 6 }, 600, 30).map((t) => t.label), ["2010", "2011", "2012"]);
  assert.deepEqual(yearTicks(dates, { lo: 0, span: 6 }, 100, 40).map((t) => t.label), ["2010", "2012"]);
  assert.equal(episodeNumber("HoP 275", 0), "275");
  assert.equal(episodeNumber("Prologue", 4), "5");
});
