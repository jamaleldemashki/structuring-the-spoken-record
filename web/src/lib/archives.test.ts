import test from "node:test";
import assert from "node:assert/strict";
import { archiveHref, archivePath, otherArchives, readArchives, type Archive } from "./archives.ts";

const main: Archive = { path: "", id: "main-podcast", title: "Main Podcast" };
const second: Archive = { path: "second-series", id: "second-series", title: "Second Series", subtitle: "talks" };

test("the address names the archive's folder, and only a well formed one", () => {
  assert.equal(archivePath(""), "");
  assert.equal(archivePath("?archive=second-series"), "second-series");
  assert.equal(archivePath("?archive=../secret"), "");
  assert.equal(archivePath("?archive=Second"), "");
});

test("the switch offers every archive but the open one", () => {
  assert.deepEqual(otherArchives([main, second], ""), [second]);
  assert.deepEqual(otherArchives([main, second], "second-series"), [main]);
  assert.deepEqual(otherArchives([main], ""), []);
});

test("switching opens the other archive's home page and keeps other parameters", () => {
  assert.equal(archiveHref(second, ""), "./?archive=second-series#/");
  assert.equal(archiveHref(main, "?archive=second-series"), "./#/");
  assert.equal(archiveHref(main, "?archive=second-series&lang=en"), "./?lang=en#/");
  assert.equal(archiveHref(second, "?lang=en"), "./?lang=en&archive=second-series#/");
});

test("a missing or malformed list offers nothing, and bad entries are left out", () => {
  assert.deepEqual(readArchives(null), []);
  assert.deepEqual(readArchives({ archives: "x" }), []);
  assert.deepEqual(readArchives({ archives: [main, { path: "../x", id: "x", title: "X" }, { path: "y", id: "y", title: " " }, second] }),
    [main, second]);
});
