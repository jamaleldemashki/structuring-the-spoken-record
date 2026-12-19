import { test } from "node:test";
import assert from "node:assert/strict";
import { ReminderClock, type ReminderStore } from "./reminder.ts";

const MIN = 60_000;
/** A clock with a hand-turned time and timers, and the cards it showed. */
function rig(store: ReminderStore | null = null) {
  let now = 0, next = 1;
  const timers = new Map<number, { at: number; fn: () => void }>();
  const shown: number[] = [];
  const clock = new ReminderClock(5 * MIN, {
    now: () => now,
    setTimer: (fn, ms) => { const id = next++; timers.set(id, { at: now + ms, fn }); return id; },
    clearTimer: (id) => { timers.delete(id as number); },
    store,
    show: (m) => shown.push(m),
  });
  const advance = (ms: number) => {
    const end = now + ms;
    for (;;) {
      const due = [...timers.entries()].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      now = due[1].at; timers.delete(due[0]); due[1].fn();
    }
    now = end;
  };
  return { clock, shown, advance, timers };
}
const map = { enabled: true, visible: true, onMap: true, hasButton: true, busy: false };

test("nothing counts before the map is entered, then every screen with the button counts", () => {
  const { clock, shown, advance } = rig();
  clock.update({ ...map, onMap: false });
  advance(20 * MIN);
  assert.deepEqual(shown, [], "browsing other pages before the map starts nothing");
  clock.update({ onMap: true });
  advance(2 * MIN);
  clock.update({ onMap: false }); // to Episodes: the clock goes on, not from zero
  advance(3 * MIN);
  assert.deepEqual(shown, [5]);
});

test("one card every interval, never two timers", () => {
  const { clock, shown, advance, timers } = rig();
  clock.update(map);
  for (let i = 0; i < 10; i++) clock.update({ onMap: i % 2 === 0 }); // much internal navigation
  assert.equal(timers.size, 1);
  advance(5 * MIN); clock.update({ busy: true }); // the card is open: the clock waits
  advance(10 * MIN);
  assert.deepEqual(shown, [5]);
  clock.update({ busy: false }); // dismissed
  advance(5 * MIN);
  assert.deepEqual(shown, [5, 10]);
});

test("hidden time, the panel and the way in do not count", () => {
  const { clock, shown, advance } = rig();
  clock.update(map);
  advance(4 * MIN);
  clock.update({ visible: false }); advance(30 * MIN); clock.update({ visible: true });
  clock.update({ busy: true }); advance(30 * MIN); clock.update({ busy: false });
  clock.update({ hasButton: false }); advance(30 * MIN); clock.update({ hasButton: true });
  assert.deepEqual(shown, []);
  assert.equal(clock.elapsed, 4 * MIN);
  advance(MIN);
  assert.deepEqual(shown, [5]);
});

test("taking part starts the count again", () => {
  const { clock, shown, advance } = rig();
  clock.update(map);
  advance(4 * MIN);
  clock.restart(); // sent feedback
  advance(4 * MIN);
  assert.deepEqual(shown, []);
  advance(MIN);
  assert.deepEqual(shown, [9], "the card names the whole time explored");
});

test("the count survives a reload of the tab", () => {
  const data = new Map<string, string>();
  const store = { get: (k: string) => data.get(k) ?? null, set: (k: string, v: string) => void data.set(k, v) };
  const first = rig(store);
  first.clock.update(map); first.advance(3 * MIN); first.clock.update({ visible: false });
  const second = rig(store);
  second.clock.update({ ...map, onMap: false }); // reloaded on another page: already started
  second.advance(2 * MIN);
  assert.deepEqual(second.shown, [5]);
});

test("switched off: no timer at all", () => {
  const { clock, timers, advance, shown } = rig();
  clock.update({ ...map, enabled: false });
  advance(60 * MIN);
  assert.equal(timers.size, 0); assert.deepEqual(shown, []);
});
