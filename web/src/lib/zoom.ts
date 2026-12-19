// Zooming with the wheel, the same way for a mouse and a trackpad.
//
// A trackpad sends many small steps per gesture, a mouse a few large ones, and a Mac mouse turned
// slowly only very small ones. Browsers report these in different units too. So the step is
// converted to pixels first, and a step after a pause counts for at least one notch's worth of
// scrolling. Otherwise a slow turn of the wheel would hardly move the view.
//
// One notch of a mouse (100 pixels) zooms by about 17%, as in the first prototype: many small
// steps that the glide joins into one movement, rather than a few large jumps.

const PER_PIXEL = 0.0016;
/** A pinch on a trackpad reports much smaller numbers than scrolling. */
const PER_PIXEL_PINCH = 0.012;
const LONGEST_STEP = 240;
const SHORTEST_STEP_AFTER_PAUSE = 90;
const PAUSE_MS = 80;

export interface WheelStep {
  deltaY: number;
  /** 0 pixels, 1 lines, 2 pages, as in WheelEvent. */
  deltaMode: number;
  /** Browsers report a trackpad pinch as a wheel event with the Ctrl key held. */
  ctrlKey: boolean;
}

/** By how much one wheel event multiplies the zoom. */
export function wheelFactor(ev: WheelStep, sinceLastMs: number): number {
  let pixels = ev.deltaY * (ev.deltaMode === 1 ? 33 : ev.deltaMode === 2 ? 400 : 1);
  if (!pixels) return 1;
  if (ev.ctrlKey) return Math.exp(-Math.sign(pixels) * Math.min(Math.abs(pixels), LONGEST_STEP) * PER_PIXEL_PINCH);
  let size = Math.min(Math.abs(pixels), LONGEST_STEP);
  if (sinceLastMs >= PAUSE_MS) size = Math.max(size, SHORTEST_STEP_AFTER_PAUSE);
  return Math.exp(-Math.sign(pixels) * size * PER_PIXEL);
}

/**
 * How fast the zoom closes in on its target, per second: each moment it covers the same share of
 * the remaining way, as the camera of the first prototype did (notes/prototypes/template.html).
 * Measured in time, not in frames, so a slow frame makes a longer step instead of a jolt.
 * A trackpad or a pinch already moves smoothly, so the view follows the fingers closely (90% of
 * the way in about 0.1 s); the large steps of a mouse wheel are joined into a short glide (about
 * 0.25 s). Programmatic zooms (buttons) glide like the mouse.
 */
export const RATE = { fine: 22, notch: 9 };

/** A pinch, or the small, frequent steps of a trackpad, rather than the notches of a mouse wheel. */
export const isFine = (ev: WheelStep) => ev.ctrlKey || (ev.deltaMode === 0 && Math.abs(ev.deltaY) < 50);

/**
 * Glides the zoom to its target around a point: the wheel, the zoom buttons and anything else
 * that zooms. New input only moves the target, so fast scrolling never queues up and a glide can
 * always be turned round. `apply` draws one zoom level.
 */
export function zoomGlide(current: () => number, apply: (level: number, at: { x: number; y: number }) => void,
  limits: () => [number, number], instant: () => boolean) {
  let target = 0, at = { x: 0, y: 0 }, frame = 0, last = 0, then = 0, rate = RATE.notch;
  const step = (time: number) => {
    const now = current();
    const gap = Math.log(target / now);
    const dt = Math.min(0.1, Math.max(0, (time - then) / 1000));
    then = time;
    const done = Math.abs(gap) < 0.002 || instant();
    apply(done ? target : now * Math.exp(gap * (1 - Math.exp(-dt * rate))), at);
    frame = done ? 0 : requestAnimationFrame(step);
  };
  const go = (level: number, point: { x: number; y: number }) => {
    const [lo, hi] = limits();
    target = Math.min(hi, Math.max(lo, level));
    at = point;
    if (!frame) { then = performance.now(); frame = requestAnimationFrame(step); }
  };
  return {
    wheel(ev: WheelStep, point: { x: number; y: number }) {
      const time = performance.now();
      rate = isFine(ev) ? RATE.fine : RATE.notch;
      // A gesture that starts from rest starts from where the view is now.
      go((frame ? target : current()) * wheelFactor(ev, time - last), point);
      last = time;
    },
    /** Zooms by a factor, counted from where a glide under way is heading. */
    by(factor: number, point: { x: number; y: number }) { rate = RATE.notch; go((frame ? target : current()) * factor, point); },
    active: () => frame !== 0,
    stop() { cancelAnimationFrame(frame); frame = 0; },
  };
}
