export interface CalloutIn { id: string; x: number; y: number; w: number; h: number } // anchor point and the label's measured box, in px
export interface CalloutOut { id: string; side: 'left' | 'right'; left: number; top: number; line: [number, number][] }

/** Which way r turns from the line p→q: -1, 0 or 1. */
const turn = (p: number[], q: number[], r: number[]) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
/** Whether two leaders' slanted legs (elbow to anchor) cross. */
const crosses = (a: CalloutOut, b: CalloutOut) => {
  const [p, q] = a.line.slice(1);
  const [r, s] = b.line.slice(1);
  return turn(p, q, r) * turn(p, q, s) < 0 && turn(r, s, p) * turn(r, s, q) < 0;
};

/** Stack labels in columns down the left and right edges, nearest their anchors, never overlapping. A label goes to
 *  the side its anchor is on, measured from `centre` (the town's middle on screen; the canvas middle by default). No
 *  label sits above `minTop`, the foot of whatever covers the top of the map. */
export function layoutCallouts(items: CalloutIn[], width: number, height: number, margin = 16, gap = 8, centre = width / 2, minTop = 0): CalloutOut[] {
  const place = (col: CalloutIn[], side: 'left' | 'right'): CalloutOut[] => {
    // Downward pass: each box sits at its anchor, pushed down past the one above.
    const tops: number[] = [];
    col.forEach((c, k) => tops.push(Math.max(c.y - c.h / 2, k ? tops[k - 1] + col[k - 1].h + gap : 0, minTop)));
    // Upward pass: pull back from the bottom edge; skipped when the column is taller than the height.
    const up = [...tops];
    for (let k = col.length - 1; k >= 0; k--) {
      const limit = k === col.length - 1 ? height : up[k + 1] - gap;
      up[k] = Math.min(up[k], limit - col[k].h);
    }
    const final = col.length && up[0] >= minTop ? up : tops;
    return col.map((c, k) => {
      const left = side === 'left' ? margin : width - margin - c.w;
      const edge = side === 'left' ? left + c.w : left;
      const mid = final[k] + c.h / 2;
      const elbow = side === 'left' ? edge + 18 : edge - 18;
      return { id: c.id, side, left, top: final[k], line: [[edge, mid], [elbow, mid], [c.x, c.y]] };
    });
  };
  const out: CalloutOut[] = [];
  for (const side of ['left', 'right'] as const) {
    let col = items.filter((i) => (i.x > centre) === (side === 'right')).sort((a, b) => a.y - b.y);
    let placed = place(col, side);
    // Sorting by anchor height alone can still cross two leaders when labels are pushed past their anchors:
    // swap such neighbours and lay out again (one pass per label is plenty for a handful).
    for (let pass = 0; pass < col.length; pass++) {
      const k = placed.findIndex((o, k) => k > 0 && crosses(placed[k - 1], o));
      if (k < 0) break;
      col = [...col.slice(0, k - 1), col[k], col[k - 1], ...col.slice(k + 1)];
      placed = place(col, side);
    }
    out.push(...placed);
  }
  return out;
}
