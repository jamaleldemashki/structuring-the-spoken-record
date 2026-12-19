// One motion language for the whole app, taken from the first prototype (notes/prototypes/template.html):
// things enter by rising a little and fading in, leave faster than they came, and the camera and
// the page glide on the same curve. The durations and curves here are the same as the tokens in
// app.css (--quick, --base, --slow, --ease), so CSS and script move alike.
//
// Every transition here is a Svelte transition, so it can be interrupted: a panel that is closed
// while it is still opening turns round from where it is. Under reduced motion they all take no time
// and things simply appear and disappear.
import type { TransitionConfig } from "svelte/transition";

export const DURATION = { quick: 200, base: 350, slow: 600 } as const;

export const reducedMotion = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A CSS cubic-bezier curve as a function of time, for script-driven motion. */
export function cubicBezier(x1: number, y1: number, x2: number, y2: number) {
  const at = (a: number, b: number, t: number) => ((1 - 3 * b + 3 * a) * t + (3 * b - 6 * a)) * t * t + 3 * a * t;
  const slope = (a: number, b: number, t: number) => 3 * (1 - 3 * b + 3 * a) * t * t + 2 * (3 * b - 6 * a) * t + 3 * a;
  return (x: number) => {
    if (x <= 0 || x >= 1) return Math.min(1, Math.max(0, x));
    let t = x;
    for (let i = 0; i < 6; i++) {
      const d = slope(x1, x2, t);
      if (Math.abs(d) < 1e-6) break;
      t -= (at(x1, x2, t) - x) / d;
    }
    return at(y1, y2, Math.min(1, Math.max(0, t)));
  };
}

/** --ease: fast start, long soft landing. Used for nearly everything that moves. */
export const ease = cubicBezier(0.2, 0.8, 0.2, 1);
/** The way out: starts gently and leaves quickly, so the next thing is not kept waiting. */
export const easeIn = cubicBezier(0.4, 0, 1, 1);

const still: TransitionConfig = { duration: 0 };

/** A page or a block arriving: rises a few pixels and fades in. */
export function rise(_: Element, { delay = 0, y = 12, duration = 450 }: { delay?: number; y?: number; duration?: number } = {}): TransitionConfig {
  if (reducedMotion()) return still;
  return { delay, duration, easing: ease, css: (t, u) => `opacity: ${t}; transform: translateY(${u * y}px)` };
}

/** A page or a block leaving: lifts slightly and fades, faster than it came. */
export function lift(_: Element, { y = -8, duration = DURATION.quick }: { y?: number; duration?: number } = {}): TransitionConfig {
  if (reducedMotion()) return still;
  return { duration, easing: easeIn, css: (t, u) => `opacity: ${t}; transform: translateY(${u * y}px)` };
}

/**
 * A panel coming in from the edge it belongs to: from the right on a wide screen, from below on a
 * phone, where panels are sheets at the bottom. Out it goes the same way, faster.
 */
export function slide(node: Element, { from = "end" as "end" | "start" } = {}): TransitionConfig {
  if (reducedMotion()) return still;
  const sheet = typeof window !== "undefined" && window.innerWidth <= 760;
  const distance = sheet ? Math.min(120, (node as HTMLElement).offsetHeight * 0.3) : 40;
  const sign = from === "end" ? 1 : -1;
  return { duration: DURATION.base + 100, easing: ease,
    css: (t, u) => `opacity: ${Math.min(1, t * 1.6)}; transform: ${sheet ? `translateY(${u * distance}px)` : `translateX(${sign * u * distance}px)`}` };
}

/** A small surface that opens from a control: a list of suggestions, a menu. */
export function pop(_: Element, { y = -4, duration = DURATION.quick }: { y?: number; duration?: number } = {}): TransitionConfig {
  if (reducedMotion()) return still;
  return { duration, easing: ease, css: (t, u) => `opacity: ${t}; transform: translateY(${u * y}px) scale(${0.98 + 0.02 * t}); transform-origin: top center` };
}
