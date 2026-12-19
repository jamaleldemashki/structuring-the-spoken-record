import { test } from "node:test";
import assert from "node:assert/strict";
import cytoscape from "cytoscape";

// A browser just big enough for the light layers: canvases that draw nothing, observers that
// observe nothing, and an animation frame clock the test turns by hand.
let frames: Array<(t: number) => void> = [], now = 0, drawn = 0;
const ctx = new Proxy({}, { get: (_, k) => (k === "arc" ? () => { drawn++; } : typeof k === "string" && /^[a-z]/.test(k) && k !== "globalAlpha" ? () => ({ addColorStop() {} }) : undefined), set: () => true });
Object.assign(globalThis, {
  document: { documentElement: {}, hidden: false, createElement: () => ({ getContext: () => ctx }), addEventListener() {}, removeEventListener() {} },
  getComputedStyle: () => ({ colorScheme: "light", getPropertyValue: () => "#123456" }),
  matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
  ResizeObserver: class { observe() {} disconnect() {} },
  MutationObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame: (f: (t: number) => void) => frames.push(f),
  cancelAnimationFrame: () => { frames = []; },
  devicePixelRatio: 1,
});
const { startLight, burstLanes, BURST_MS } = await import("./mapLight.ts");
const canvas = () => ({ clientWidth: 800, clientHeight: 600, width: 0, height: 0, getContext: () => ctx }) as unknown as HTMLCanvasElement;
/** Runs the frames due, `ms` later; returns how many there were. */
function tick(ms: number) { now += ms; const due = frames; frames = []; due.forEach((f) => f(now)); return due.length; }

// A relation A to B, one B to A, a shared discussion A and C (undirected), a dimmed relation A to D
// and a relation between others.
function graph() {
  const cy = cytoscape({ headless: true, styleEnabled: true, layout: { name: "preset" }, elements: [
    ...["A", "B", "C", "D", "E"].map((id, i) => ({ group: "nodes" as const, data: { id, type: "person" }, position: { x: 100 * i, y: 100 * (i % 2) } })),
    { group: "edges", data: { id: "ab", source: "A", target: "B" }, classes: "relation" },
    { group: "edges", data: { id: "ba", source: "B", target: "A" }, classes: "relation" },
    { group: "edges", data: { id: "ca", source: "C", target: "A" }, classes: "co" },
    { group: "edges", data: { id: "ad", source: "A", target: "D" }, classes: "relation dim" },
    { group: "edges", data: { id: "be", source: "B", target: "E" }, classes: "relation" },
  ] });
  made.push(cy);
  return cy;
}
// Without a renderer cytoscape puts every element at 0 on screen; here the screen is the model.
const made: cytoscape.Core[] = [];
const proto = Object.getPrototypeOf(cytoscape({ headless: true }).collection()) as { renderedPosition: unknown };
proto.renderedPosition = function (this: cytoscape.NodeSingular) { return this.position(); };
test.after(() => made.forEach((cy) => cy.destroy()));

test("entering the map lights every visible named relation, subject to object", () => {
  const lanes = burstLanes(graph(), null);
  assert.deepEqual(lanes.map((l) => `${l.edge.id()}:${l.from}`).sort(), ["ab:source", "ba:source", "be:source"]);
});

test("a selected topic lights its outgoing relations and its undirected links, leaving from it", () => {
  const lanes = burstLanes(graph(), "A");
  // ba comes in (left out), ad is dimmed (left out), be is not A's; ca is undirected and leaves from A.
  assert.deepEqual(lanes.map((l) => `${l.edge.id()}:${l.from}`).sort(), ["ab:source", "ca:target"]);
  assert.deepEqual(burstLanes(graph(), "missing"), []);
});

test("a burst runs for its time, a new one replaces it, and the loop stops when nothing moves", () => {
  frames = []; now = 0;
  const cy = graph();
  let selected: string | null = null;
  const light = startLight(cy, canvas(), canvas(), () => selected, () => false);
  tick(16);
  assert.equal(frames.length, 0, "on paper with nothing selected the layers wait for cytoscape");
  light.flash(null);
  assert.equal(frames.length, 1);
  drawn = 0; tick(16); tick(1000);
  assert.ok(drawn > 0, "the lights are drawn");
  assert.equal(light.burst?.from, null);
  // Selecting B replaces the burst at once, and its time starts again.
  light.flash("B");
  assert.equal(frames.length, 1, "one loop, not two");
  tick(16);
  assert.deepEqual(light.burst, { from: "B", ran: 16 });
  for (let t = 0; t < BURST_MS; t += 100) tick(100);
  assert.equal(light.burst, null, "over after its time");
  assert.equal(frames.length, 0, "and the loop has stopped");
  drawn = 0; cy.emit("render"); tick(16);
  assert.equal(drawn, 0, "a zoom or pan draws no lights");
  // The pulse around a selection keeps the loop going, without lights.
  selected = "A"; light.wake(); tick(16);
  assert.equal(frames.length, 1);
  light.calm();
  light.stop();
  assert.equal(frames.length, 0, "stopping leaves no frame behind");
});

test("time while the map is paused does not count", () => {
  frames = []; now = 0;
  let paused = true;
  const light = startLight(graph(), canvas(), canvas(), () => null, () => paused);
  light.flash(null);
  for (let t = 0; t < 2 * BURST_MS; t += 500) { tick(500); light.wake(); }
  assert.deepEqual(light.burst, { from: null, ran: 0 });
  paused = false; light.wake(); tick(16); tick(16);
  assert.equal(light.burst?.ran, 16);
  light.stop();
});
