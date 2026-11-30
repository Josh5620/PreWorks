export interface CalloutIn { id: string; x: number; y: number; w: number; h: number } // anchor point and the label's measured box, in px
export interface CalloutOut { id: string; side: 'left' | 'right'; left: number; top: number; line: [number, number][] }

/** Stack labels in columns down the left and right edges, nearest their anchors, never overlapping. */
export function layoutCallouts(items: CalloutIn[], width: number, height: number, margin = 16, gap = 8): CalloutOut[] {
  const out: CalloutOut[] = [];
  for (const side of ['left', 'right'] as const) {
    const col = items.filter((i) => (i.x > width / 2) === (side === 'right')).sort((a, b) => a.y - b.y);
    // Downward pass: each box sits at its anchor, pushed down past the one above.
    const tops: number[] = [];
    col.forEach((c, k) => tops.push(Math.max(c.y - c.h / 2, k ? tops[k - 1] + col[k - 1].h + gap : 0, 0)));
    // Upward pass: pull back from the bottom edge; skipped when the column is taller than the height.
    const up = [...tops];
    for (let k = col.length - 1; k >= 0; k--) {
      const limit = k === col.length - 1 ? height : up[k + 1] - gap;
      up[k] = Math.min(up[k], limit - col[k].h);
    }
    const final = col.length && up[0] >= 0 ? up : tops;
    col.forEach((c, k) => {
      const left = side === 'left' ? margin : width - margin - c.w;
      const edge = side === 'left' ? left + c.w : left;
      const mid = final[k] + c.h / 2;
      const elbow = side === 'left' ? edge + 18 : edge - 18;
      out.push({ id: c.id, side, left, top: final[k], line: [[edge, mid], [elbow, mid], [c.x, c.y]] });
    });
  }
  return out;
}
