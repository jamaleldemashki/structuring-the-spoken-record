// A portrait that is clicked flies to where the same portrait appears next, for example from a
// card on the home page into the details panel. The eye follows the person across the change of
// page. launch() remembers the picture and its place; the land action on the next picture with the
// same source plays the flight. Nothing happens under reduced motion or when nothing lands soon.

import { DURATION, reducedMotion } from "./motion.ts";

const WAIT_MS = 2500;
let pending: { src: string; rect: DOMRect; at: number } | null = null;

const reduced = reducedMotion;
const file = (src: string) => src.split("/").pop() ?? src;

export function launch(img: HTMLImageElement | null | undefined) {
  if (!img || reduced()) return;
  pending = { src: img.currentSrc || img.src, rect: img.getBoundingClientRect(), at: performance.now() };
}

/** Svelte action for the picture that receives a flight. */
export function land(node: HTMLImageElement) {
  const from = pending;
  if (!from || performance.now() - from.at > WAIT_MS || file(node.src) !== file(from.src)) return;
  pending = null;
  node.style.visibility = "hidden";
  // Wait two frames, so panels that slide in have their place before the flight aims at it.
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const to = node.getBoundingClientRect();
    if (!to.width) { node.style.visibility = ""; return; }
    const flyer = node.cloneNode() as HTMLImageElement;
    Object.assign(flyer.style, { position: "fixed", zIndex: "100", left: `${from.rect.left}px`, top: `${from.rect.top}px`,
      width: `${from.rect.width}px`, height: `${from.rect.height}px`, borderRadius: "50%", objectFit: "cover", objectPosition: "top",
      pointerEvents: "none", visibility: "visible", margin: "0" });
    document.body.appendChild(flyer);
    const move = `translate(${to.left - from.rect.left}px, ${to.top - from.rect.top}px) scale(${to.width / from.rect.width})`;
    const done = () => { node.style.visibility = ""; flyer.remove(); };
    const animation = flyer.animate([{ transform: "none", transformOrigin: "0 0" }, { transform: move, transformOrigin: "0 0" }],
      { duration: DURATION.slow + 100, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)", fill: "forwards" });
    animation.onfinish = done; animation.oncancel = done;
  }));
}
