import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react';
import { TILE_ROAD, type CityMap, type MapEdit } from '../api';
import { token } from '../lib/colour';
import { drawPlace, terraceOf } from '../lib/buildings';
import { placeAtTile, placesById, xyOf } from '../lib/geometry';
import { drawAreas, drawNames, drawSigns, signBoxes, drawTown, fitView, palette, prepCanvas, tileAtPoint, tilesOf, type Insets, type View } from '../lib/town';
import { useSize } from '../lib/useSize';
import type { DraftDisruption } from './draft';

export const EDIT_CHOICES: { value: MapEdit['kind']; label: string }[] = [
  { value: 'home', label: 'Home' },
  { value: 'shop', label: 'Shop' },
  { value: 'work', label: 'Work' },
  { value: 'civic', label: 'Civic' },
  { value: 'park', label: 'Park' },
  { value: 'road', label: 'Road' },
  { value: 'empty', label: 'Empty' },
];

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
  /** The map editor is the tool in use: tiles outline on hover and one click lifts a block. */
  editing: boolean;
  /** The block lifted for editing, with its picker open beside it. */
  lifted: number | null;
  onPick: (kind: MapEdit['kind']) => void;
  onClosePicker: () => void;
  /** The keyboard cursor moved onto this tile. */
  onCursor: (tile: number) => void;
  label: string;
  describedBy: string;
}

/** The New run map: the town, placed disruptions, and outlines showing where the next click would go. */
export default function EditorMap(p: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const view = useRef<View>({ ox: 0, oy: 0, ts: 16 });
  const size = useSize(() => canvasRef.current?.parentElement);
  const [hover, setHover] = useState<number | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  const [focused, setFocused] = useState(false);
  const places = useMemo(() => placesById(p.map), [p.map]);
  const byTile = useMemo(() => placeAtTile(p.map), [p.map]);
  const pickerRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (p.lifted !== null) pickerRef.current?.querySelector('button')?.focus();
  }, [p.lifted]);

  useEffect(() => setCursor(null), [p.map]);

  const target = focused && cursor !== null ? cursor : hover;
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || size.w === 0) return;
    const ctx = prepCanvas(canvas, size.w, size.h);
    const v = fitView(p.map, size.w, size.h, p.insets);
    view.current = v;
    // Where the grid sits, for the browser test to click exact tiles.
    canvas.dataset.grid = `${v.ox.toFixed(2)},${v.oy.toFixed(2)},${v.ts.toFixed(3)}`;
    const { ox, oy, ts } = v;
    const P = palette();
    drawTown(ctx, p.map, v, size.w, size.h, P);
    if (p.lifted !== null) {
      // the picked block, raised: its flat drawing is covered first, then a shadow, a side wall and the top
      const [lx, ly] = xyOf(p.map, p.lifted);
      const cx = ox + lx * ts;
      const cy = oy + ly * ts;
      const lift = ts * 0.2;
      ctx.save();
      ctx.fillStyle = P.ground;
      ctx.fillRect(cx, cy, ts, ts);
      const place = byTile.get(p.lifted);
      if (place) drawPlace(ctx, p.map, v, place, terraceOf(p.map, place.place_id), undefined, lift);
      else {
        ctx.fillStyle = 'rgba(40, 40, 30, 0.34)';
        ctx.fillRect(cx + ts * 0.1 + lift * 0.5, cy + ts * 0.1 + lift * 0.4, ts, ts);
        ctx.fillStyle = 'rgba(40, 40, 30, 0.55)';
        ctx.fillRect(cx, cy - lift + ts - 1, ts, lift + 1);
        ctx.fillStyle = p.map.tiles[p.lifted] === TILE_ROAD ? P.road : P.ground;
        ctx.fillRect(cx, cy - lift, ts, ts);
        ctx.strokeStyle = P.hair;
        ctx.strokeRect(cx + 0.5, cy - lift + 0.5, ts - 1, ts - 1);
      }
      ctx.restore();
    }
    drawAreas(ctx, p.map, v, P, p.list, places);
    drawNames(ctx, p.map, v, signBoxes(p.map, v, p.list, places, true));

    const square = (t: number, style: 'ok' | 'bad' | 'cursor') => {
      const [x, y] = xyOf(p.map, t);
      ctx.save();
      if (style === 'cursor') {
        ctx.lineWidth = 2.5;
        ctx.strokeStyle = P.reach;
        ctx.strokeRect(ox + x * ts - 2, oy + y * ts - 2, ts + 4, ts + 4);
      } else {
        ctx.lineWidth = 2;
        ctx.strokeStyle = style === 'bad' ? P.ink : P.reach;
        if (style === 'bad') ctx.setLineDash([4, 3]);
        ctx.strokeRect(ox + x * ts + 1, oy + y * ts + 1, ts - 2, ts - 2);
      }
      ctx.restore();
    };

    // the closure being drawn: small squares along the line, magenta if allowed, grey if not
    if (p.pending !== null && target !== null) {
      const line = p.preview(target);
      if (line) {
        ctx.save();
        ctx.globalAlpha = 0.55;
        ctx.fillStyle = line.ok ? P.reach : token('--ended');
        for (const t of line.tiles) {
          const [x, y] = xyOf(p.map, t);
          ctx.fillRect(ox + x * ts + ts * 0.3, oy + y * ts + ts * 0.3, ts * 0.4, ts * 0.4);
        }
        ctx.restore();
      }
    }
    if (p.pending !== null) square(p.pending, 'ok');

    drawSigns(ctx, p.map, v, P, p.list, places, () => 'on', true);

    // the selected disruption: a dashed magenta box round all its tiles
    if (p.selected !== null && p.list[p.selected]) {
      const tiles = tilesOf(p.list[p.selected], places).map((t) => xyOf(p.map, t));
      if (tiles.length) {
        const xs = tiles.map((t) => t[0]);
        const ys = tiles.map((t) => t[1]);
        const pad = ts * 0.3;
        ctx.save();
        ctx.lineWidth = 2;
        ctx.strokeStyle = P.reach;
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
    else if (p.editing && target !== null && target !== p.lifted) square(target, 'ok');
    if (focused && cursor !== null) square(cursor, 'cursor');
  }, [p, places, byTile, size, target, focused, cursor]);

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

  const picker = () => {
    const v = fitView(p.map, size.w, size.h, p.insets);
    const [x, y] = xyOf(p.map, p.lifted!);
    const W = 150;
    const right = v.ox + (x + 1) * v.ts + 10;
    const left = right + W > size.w ? v.ox + x * v.ts - W - 10 : right;
    const top = Math.max(8, Math.min(size.h - 280, v.oy + y * v.ts - 12));
    const here = byTile.get(p.lifted!)?.kind ?? (p.map.tiles[p.lifted!] === TILE_ROAD ? 'road' : 'empty');
    const close = () => {
      p.onClosePicker();
      canvasRef.current?.focus();
    };
    return (
      <div
        ref={pickerRef}
        className="editpick"
        role="group"
        aria-label="Change this tile to"
        style={{ left, top, width: W }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault();
            close();
          }
        }}
      >
        {EDIT_CHOICES.map((c) => (
          <button key={c.value} type="button" aria-pressed={here === c.value} onClick={() => p.onPick(c.value)}>
            {c.label}
          </button>
        ))}
      </div>
    );
  };

  const over = onTile(hover);
  const cursorStyle =
    hover === null ? 'default' : p.editing ? 'pointer' : p.placing ? (p.why(hover) ? 'not-allowed' : 'crosshair') : over !== null && over >= 0 ? 'pointer' : 'default';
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
      {p.lifted !== null && picker()}
      {tip && (
        <div className="tip wide" style={{ left: Math.min(window.innerWidth - 360, tip.x + 14), top: tip.y + 16 }}>
          Can’t place here
          <span>{tip.text}</span>
        </div>
      )}
    </>
  );
}
