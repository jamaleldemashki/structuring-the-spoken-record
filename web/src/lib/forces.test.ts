import { test } from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_SETTINGS, makeSimulation, partnersInView, seed, settle, type SimLink, type SimNode } from "./forces.ts";

// Two hubs with 25 partners of their own each and 6 in common, as on the map where two much
// discussed people share a few topics.
function twoHubs() {
  const links: SimLink[] = [];
  for (let i = 0; i < 25; i++) links.push({ id: `a${i}`, source: "A", target: `a${i}` }, { id: `b${i}`, source: "B", target: `b${i}` });
  for (let i = 0; i < 6; i++) links.push({ id: `sa${i}`, source: "A", target: `s${i}` }, { id: `sb${i}`, source: "B", target: `s${i}` });
  const ids = [...new Set(links.flatMap((l) => [l.source as string, l.target as string]))];
  return { links, ids };
}

function layOut(hubCharge: number) {
  const { links, ids } = twoHubs();
  const nodes: SimNode[] = ids.map((id) => ({ id, r: 14 }));
  const simLinks = links.map((l) => ({ ...l }));
  seed(nodes, simLinks, new Map());
  settle(makeSimulation(nodes, simLinks, { ...DEFAULT_SETTINGS, hubCharge, aspect: 1 }).alpha(1));
  const at = new Map(nodes.map((n) => [n.id, n]));
  const dist = (a: string, b: string) => Math.hypot(at.get(a)!.x! - at.get(b)!.x!, at.get(a)!.y! - at.get(b)!.y!);
  // Partners of one hub lying nearer to the other: their neighbourhoods run into each other.
  let mixed = 0;
  for (let i = 0; i < 25; i++) { if (dist(`a${i}`, "B") < dist(`a${i}`, "A")) mixed++; if (dist(`b${i}`, "A") < dist(`b${i}`, "B")) mixed++; }
  const xs = nodes.map((n) => n.x!), ys = nodes.map((n) => n.y!);
  const area = (Math.max(...xs) - Math.min(...xs)) * (Math.max(...ys) - Math.min(...ys));
  return { hubs: dist("A", "B"), mixed, area };
}

test("partners are counted once per pair and links to episodes on the line do not count", () => {
  const p = partnersInView([{ id: "1", source: "a", target: "b" }, { id: "2", source: "b", target: "a" }, { id: "3", source: "a", target: "e", weak: true }]);
  assert.equal(p.get("a")!.size, 1);
  assert.equal(p.get("e"), undefined);
});

test("two hubs keep their neighbourhoods apart, and room for hubs does not make the picture larger", () => {
  // Their own partners hang on one hub each (leaves): they spread around it, so the two neighbourhoods
  // do not run into each other even without room for hubs; with it the picture is no larger.
  const off = layOut(0), on = layOut(DEFAULT_SETTINGS.hubCharge!);
  assert.equal(on.mixed, 0, "no partner lies nearer to the other hub");
  assert.ok(on.hubs >= off.hubs, `hubs not closer (${off.hubs.toFixed(0)} -> ${on.hubs.toFixed(0)})`);
  assert.ok(on.area < off.area * 1.3, `the picture about as large (${(on.area / off.area).toFixed(2)})`);
});

test("a hub with hundreds of leaves keeps them all around it, not in a ball beside it", () => {
  // A hub on a small map (a ring of ten linked to each other and to it) with 200 partners of its own:
  // what a raised slider does to Aristotle. The leaves start next to the hub, as new items do.
  const links: SimLink[] = [];
  for (let i = 0; i < 10; i++) links.push({ id: `r${i}`, source: `m${i}`, target: `m${(i + 1) % 10}` }, { id: `h${i}`, source: "H", target: `m${i}` });
  for (let i = 0; i < 200; i++) links.push({ id: `l${i}`, source: "H", target: `l${i}` });
  const ids = [...new Set(links.flatMap((l) => [l.source as string, l.target as string]))];
  const nodes: SimNode[] = ids.map((id) => ({ id, r: 14 }));
  const known = new Map([["H", { x: 0, y: 0 }], ...Array.from({ length: 10 }, (_, i) => [`m${i}`, { x: 300 * Math.cos(i), y: 300 * Math.sin(i) }] as const)]);
  seed(nodes, links, known);
  settle(makeSimulation(nodes, links, { ...DEFAULT_SETTINGS, aspect: 1 }).alpha(1));
  const at = new Map(nodes.map((n) => [n.id, n]));
  const h = at.get("H")!;
  const angles = Array.from({ length: 200 }, (_, i) => Math.atan2(at.get(`l${i}`)!.y! - h.y!, at.get(`l${i}`)!.x! - h.x!)).sort((a, b) => a - b);
  const widest = Math.max(...angles.map((a, i) => (i ? a - angles[i - 1] : a + 2 * Math.PI - angles.at(-1)!)));
  assert.ok(widest < Math.PI / 4, `leaves all around the hub (widest empty angle ${(widest * 180 / Math.PI).toFixed(0)} degrees)`);
  // Room for each: the leaves cover a ring at least as large as their number needs.
  const far = Array.from({ length: 200 }, (_, i) => Math.hypot(at.get(`l${i}`)!.x! - h.x!, at.get(`l${i}`)!.y! - h.y!)).sort((a, b) => a - b);
  assert.ok(2 * Math.PI * far[100] > 200 * 14, `the leaves have room (median distance ${far[100].toFixed(0)})`);
});

