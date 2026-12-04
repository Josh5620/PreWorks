// Small shared maths for the SVG charts.

/** Polyline points for one value per quarter-day, each at the middle of its quarter. */
export function linePoints(values: number[], x: (t: number) => number, y: (v: number) => number): string {
  return values.map((v, t) => `${x(t + 0.5).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
}

/** A y-axis top for the index (out of 10): 5, or 10 once the highest value needs the room,
 *  so the axis steps stay short numbers. */
export function niceMax(top: number): number {
  return top + 0.6 > 5 ? 10 : 5;
}

/** Day 1, then every 1, 2, 5, 10, 20 or 50 days, whichever leaves `gap` px between labels.
 *  `clearOfFirst` also drops a mark too close to Day 1. */
export function dayMarks(lastDay: number, pxPerDay: number, gap: number, clearOfFirst: boolean): number[] {
  const every = [1, 2, 5, 10, 20, 50].find((n) => n * pxPerDay >= gap) ?? 100;
  const out = [1];
  for (let d = every; d <= lastDay; d += every) if (!clearOfFirst || (d > 1 && (d - 1) * pxPerDay >= gap)) out.push(d);
  return out;
}
