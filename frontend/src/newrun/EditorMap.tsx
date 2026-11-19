import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react';
import type { CityMap } from '../api';
import { token } from '../lib/colour';
import { placesById, xyOf } from '../lib/geometry';
import { drawAreas, drawNames, drawSigns, signBoxes, drawTown, fitView, palette, tileAtPoint, tilesOf, type Insets, type View } from '../lib/town';
import type { DraftDisruption } from './draft';

interface Props {
  map: CityMap;
  list: DraftDisruption[];
  /** Whether a click places something (a tool is picked, or a disruption is being moved). */
  placing: boolean;
  /** A closure's first tile while its end is being picked. */
  pending: number | null;
  selected: number | null;
  insets: Insets;
  /** Why a click on this tile would be refused, or null. */
  why: (tile: number) => string | null;
  /** The closure line from `pending` to this tile, and whether it is allowed. */
  preview: (tile: number) => { tiles: number[]; ok: boolean } | null;
  onAct: (tile: number) => void;
  /** The keyboard cursor moved onto this tile. */
  onCursor: (tile: number) => void;
  label: string;
  describedBy: string;
}

/** The New run map: the town, placed disruptions, and outlines showing where the next click would go. */
export default function EditorMap(p: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const view = useRef<View>({ ox: 0, oy: 0, ts: 16 });
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [hover, setHover] = useState<number | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  const [focused, setFocused] = useState(false);
  const places = useMemo(() => placesById(p.map), [p.map]);

  useEffect(() => {
    const el = canvasRef.current?.parentElement;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => setCursor(null), [p.map]);

  const target = focused && cursor !== null ? cursor : hover;
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || size.w === 0) return;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(size.w * dpr)) canvas.width = Math.round(size.w * dpr);
    if (canvas.height !== Math.round(size.h * dpr)) canvas.height = Math.round(size.h * dpr);
    const ctx = canvas.getContext('2d')!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const v = fitView(p.map, size.w, size.h, p.insets);
    view.current = v;
    // Where the grid sits, for the browser test to click exact tiles.
    canvas.dataset.grid = `${v.ox.toFixed(2)},${v.oy.toFixed(2)},${v.ts.toFixed(3)}`;
    const { ox, oy, ts } = v;
    const P = palette();
    drawTown(ctx, p.map, v, size.w, size.h, P);
    drawAreas(ctx, p.map, v, P, p.list, places);
    drawNames(ctx, p.map, v, signBoxes(p.map, v, p.list, places, true));

    const square = (t: number, style: 'ok' | 'bad' | 'cursor') => {
      const [x, y] = xyOf(p.map, t);
      ctx.save();
      if (style === 'cursor') {
        ctx.lineWidth = 2.5;
        ctx.strokeStyle = P.action;
        ctx.strokeRect(ox + x * ts - 2, oy + y * ts - 2, ts + 4, ts + 4);
      } else {
        ctx.lineWidth = 2;
        ctx.strokeStyle = style === 'bad' ? P.ink : P.action;
        if (style === 'bad') ctx.setLineDash([4, 3]);
        ctx.strokeRect(ox + x * ts + 1, oy + y * ts + 1, ts - 2, ts - 2);
      }
      ctx.restore();
    };

    // the closure being drawn: small squares along the line, green if allowed, grey if not
    if (p.pending !== null && target !== null) {
      const line = p.preview(target);
      if (line) {
        ctx.save();
        ctx.globalAlpha = 0.55;
        ctx.fillStyle = line.ok ? P.action : token('--ended');
        for (const t of line.tiles) {
          const [x, y] = xyOf(p.map, t);
          ctx.fillRect(ox + x * ts + ts * 0.3, oy + y * ts + ts * 0.3, ts * 0.4, ts * 0.4);
        }
        ctx.restore();
      }
    }
    if (p.pending !== null) square(p.pending, 'ok');

    drawSigns(ctx, p.map, v, P, p.list, places, () => 'on', true);

    // the selected disruption: a dashed green box round all its tiles
    if (p.selected !== null && p.list[p.selected]) {
      const tiles = tilesOf(p.list[p.selected], places).map((t) => xyOf(p.map, t));
      if (tiles.length) {
        const xs = tiles.map((t) => t[0]);
        const ys = tiles.map((t) => t[1]);
        const pad = ts * 0.3;
        ctx.save();
        ctx.lineWidth = 2;
        ctx.strokeStyle = P.action;
        ctx.setLineDash([5, 4]);
        ctx.strokeRect(
          ox + Math.min(...xs) * ts - pad,
          oy + Math.min(...ys) * ts - pad,
          (Math.max(...xs) - Math.min(...xs) + 1) * ts + pad * 2,
          (Math.max(...ys) - Math.min(...ys) + 1) * ts + pad * 2,
        );
        ctx.restore();
      }
    }
    if (p.placing && target !== null) square(target, p.why(target) ? 'bad' : 'ok');
    if (focused && cursor !== null) square(cursor, 'cursor');
  }, [p, places, size, target, focused, cursor]);

  const tileAt = (e: MouseEvent) => {
    const b = canvasRef.current!.getBoundingClientRect();
    return tileAtPoint(p.map, view.current, e.clientX - b.left, e.clientY - b.top);
  };
  const onTile = (t: number | null) => (t === null ? null : p.list.findIndex((d) => tilesOf(d, places).includes(t)));

  const onMove = (e: MouseEvent) => {
    const t = tileAt(e);
    setHover(t);
    const why = t !== null && p.placing ? p.why(t) : null;
    setTip(why ? { x: e.clientX, y: e.clientY, text: why } : null);
  };
  const onKey = (e: KeyboardEvent) => {
    const mv = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, number[]>)[e.key];
    const here = cursor ?? Math.floor(p.map.height / 2) * p.map.width + Math.floor(p.map.width / 2);
    if (mv) {
      e.preventDefault();
      const n = e.shiftKey ? 5 : 1;
      const [x, y] = xyOf(p.map, here);
      const nx = Math.max(0, Math.min(p.map.width - 1, x + mv[0] * n));
      const ny = Math.max(0, Math.min(p.map.height - 1, y + mv[1] * n));
      const t = ny * p.map.width + nx;
      setCursor(t);
      p.onCursor(t);
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      setCursor(here);
      p.onAct(here);
    }
  };

  const over = onTile(hover);
  const cursorStyle =
    hover === null ? 'default' : p.placing ? (p.why(hover) ? 'not-allowed' : 'crosshair') : over !== null && over >= 0 ? 'pointer' : 'default';
  return (
    <>
      <canvas
        ref={canvasRef}
        className="mapcanvas"
        tabIndex={0}
        role="application"
        aria-label={p.label}
        aria-describedby={p.describedBy}
        style={{ cursor: cursorStyle }}
        onMouseMove={onMove}
        onMouseLeave={() => {
          setHover(null);
          setTip(null);
        }}
        onClick={(e) => {
          const t = tileAt(e);
          if (t !== null) p.onAct(t);
        }}
        onFocus={() => {
          setFocused(true);
          if (cursor === null) setCursor(Math.floor(p.map.height / 2) * p.map.width + Math.floor(p.map.width / 2));
        }}
        onBlur={() => setFocused(false)}
        onKeyDown={onKey}
      />
      {tip && (
        <div className="tip wide" style={{ left: Math.min(window.innerWidth - 360, tip.x + 14), top: tip.y + 16 }}>
          Can’t place here
          <span>{tip.text}</span>
        </div>
      )}
    </>
  );
}
