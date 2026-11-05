// Colours for the canvas and SVG, read from the CSS tokens so there is one source.

let cache: Record<string, string> | null = null;

/** A design token's value, e.g. token('--navy'). */
export function token(name: string): string {
  if (!cache) cache = {};
  if (!(name in cache)) cache[name] = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return cache[name];
}

const MAG = ['--m1', '--m2', '--m3', '--m4', '--m5', '--m6', '--m7'];

function rgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '');
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as [number, number, number];
}

/** The upset scale, smoothly from calm (0) to very upset (1). */
export function magenta(v: number): string {
  const x = Math.max(0, Math.min(0.999, v)) * 6;
  const i = Math.floor(x);
  const f = x - i;
  const a = rgb(token(MAG[i]));
  const b = rgb(token(MAG[Math.min(6, i + 1)]));
  return `rgb(${a.map((c, k) => Math.round(c + (b[k] - c) * f)).join(',')})`;
}

/** The upset scale in its 7 clear steps (for homes, so levels read at a glance). */
export function magentaStep(v: number): { colour: string; step: number } {
  const step = Math.max(0, Math.min(6, Math.floor(v * 7)));
  return { colour: token(MAG[step]), step };
}

/** A resident's dot: the scale starts one step darker so calm residents stay visible on grey roads. */
export function dotColour(v: number): string {
  return magenta(0.18 + Math.max(0, Math.min(1, v)) * 0.82);
}

export function magentaRamp(): string[] {
  return MAG.map(token);
}

/** Compare: run identity colour and line style for slot 0-3. */
export const RUN_SLOTS = [
  { colour: '--run-1', dash: '', name: 'navy, solid line' },
  { colour: '--run-2', dash: '7 4', name: 'green, dashed line' },
  { colour: '--run-3', dash: '2 3', name: 'brown, dotted line' },
  { colour: '--run-4', dash: '9 3 2 3', name: 'slate, dash-dot line' },
];
