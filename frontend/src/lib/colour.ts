// Colours for the canvas and SVG, read from the CSS tokens so there is one source.

let cache: Record<string, string> | null = null;

/** A design token's value, e.g. token('--ink'). */
export function token(name: string): string {
  if (!cache) cache = {};
  if (!(name in cache)) cache[name] = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return cache[name];
}

const U = ['--u1', '--u2', '--u3', '--u4'];

function rgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '');
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as [number, number, number];
}

/** The upset scale, smoothly from calm (0) to very upset (1). */
export function upsetColour(v: number): string {
  const x = Math.max(0, Math.min(0.999, v)) * 3;
  const i = Math.floor(x);
  const f = x - i;
  const a = rgb(token(U[i]));
  const b = rgb(token(U[i + 1]));
  return `rgb(${a.map((c, k) => Math.round(c + (b[k] - c) * f)).join(',')})`;
}

/** One of the four upset steps (see upsetStep) as its colour. */
export function stepColour(step: 1 | 2 | 3 | 4): string {
  return token('--u' + step);
}

/** Compare: run identity colour and line style for slot 0-3. */
export const RUN_SLOTS = [
  { colour: '--run-1', dash: '', name: 'ink, solid line' },
  { colour: '--run-2', dash: '7 4', name: 'green, dashed line' },
  { colour: '--run-3', dash: '2 3', name: 'brown, dotted line' },
  { colour: '--run-4', dash: '9 3 2 3', name: 'grey, dash-dot line' },
];

/** Each disruption kind's colour token, as its shading on the charts. */
export const KIND_COLOUR = { construction: '--orange', road_closure: '--yellow', roadblock: '--red' } as const;
