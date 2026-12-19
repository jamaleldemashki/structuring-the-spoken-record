// One tooltip for the analytical views: a title and a few short lines, at the pointer.
export const tip = $state<{ x: number; y: number; title: string; lines: string[] } | { x: number; y: number; title: null; lines: [] }>({ x: 0, y: 0, title: null, lines: [] });

export function showTip(ev: { clientX: number; clientY: number }, title: string, ...lines: (string | false | null | undefined)[]) {
  tip.x = ev.clientX; tip.y = ev.clientY; tip.title = title; tip.lines = lines.filter((l): l is string => !!l) as never;
}
export function hideTip() { tip.title = null; tip.lines = [] as never; }
