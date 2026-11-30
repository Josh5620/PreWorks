// Labels for the 3D town, in tidy columns down its left and right edges, each with a leader line and a dot to its spot.
// React renders the boxes; their places are set directly on every frame the scene draws, so rotating keeps them tidy.
import { useLayoutEffect, useRef } from 'react';
import { layoutCallouts, type CalloutIn } from '../lib/callouts';
import type { Insets, TownScene } from '../lib/town3d';

/** A label's widest box (the quote's title, "Resident 17 · Day 3, midday", just fits), the column's distance from the
 *  map's edge, and the room a column takes at each side. The map frames its built town between these fixed gutters
 *  (with a tile of empty ground round it), so no column covers a building and nothing jumps as labels come and go. */
export const CALLOUT_W = 170;
export const CALLOUT_MARGIN = 10;
export const CALLOUT_GUTTER = CALLOUT_MARGIN + CALLOUT_W;
/** A map's insets widened at the sides to the label gutters. */
export const withGutters = (i: Insets): Insets => ({ ...i, left: Math.max(i.left, CALLOUT_GUTTER), right: Math.max(i.right, CALLOUT_GUTTER) });

export interface CalloutItem {
  id: string;
  tone: 'ink' | 'sign' | 'ended' | 'worst' | 'action';
  title: string;
  sub?: string;
  body?: string;
  /** The spot in host px, or null when it is off-screen. */
  anchor: () => [number, number] | null;
}

/** `top`: the highest a label may sit, below whatever overlays the map's top (the New run tool rows, say). */
export default function Callouts(props: { items: CalloutItem[]; scene: TownScene | null; top?: number }) {
  const { items, scene, top = 0 } = props;
  const root = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const el = root.current;
    if (!scene || !el) return;
    const lay = () => {
      const boxes = el.querySelectorAll<HTMLElement>(':scope > .callout');
      const marks = el.querySelectorAll<SVGGElement>(':scope > svg > g');
      const index = new Map(items.map((it, i) => [it.id, i]));
      const ins: CalloutIn[] = [];
      items.forEach((it, i) => {
        const a = it.anchor();
        boxes[i].style.visibility = marks[i].style.visibility = a ? '' : 'hidden';
        if (a) ins.push({ id: it.id, x: a[0], y: a[1], w: boxes[i].offsetWidth, h: boxes[i].offsetHeight });
      });
      for (const o of layoutCallouts(ins, el.clientWidth, el.clientHeight, CALLOUT_MARGIN, 8, scene.centreX(), top)) {
        const i = index.get(o.id)!;
        boxes[i].style.left = `${o.left}px`;
        boxes[i].style.top = `${o.top}px`;
        const [halo, line, dot] = marks[i].children;
        const points = o.line.map((p) => p.join(',')).join(' ');
        halo.setAttribute('points', points);
        line.setAttribute('points', points);
        const [x, y] = o.line[o.line.length - 1];
        dot.setAttribute('cx', String(x));
        dot.setAttribute('cy', String(y));
      }
    };
    lay();
    return scene.onFrame(lay);
  }, [items, scene, top]);

  return (
    <div ref={root} className="callouts" aria-hidden="true">
      <svg>
        {items.map((it) => (
          <g key={it.id} className={it.tone}>
            {/* a light outline under each line, so it reads on the dark ground round the town as well as on the town */}
            <polyline className="halo" />
            <polyline />
            <circle r={3.5} />
          </g>
        ))}
      </svg>
      {items.map((it) => (
        <div key={it.id} className={`callout ${it.tone}`} style={{ maxWidth: CALLOUT_W }}>
          <b>{it.title}</b>
          {it.sub && <small>{it.sub}</small>}
          {it.body && <p>{it.body}</p>}
        </div>
      ))}
    </div>
  );
}
