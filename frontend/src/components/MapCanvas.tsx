import { useCallback, useEffect, useRef, type MouseEvent } from 'react';
import { TILE_BUILDING, TILE_ROAD, type CityMap, type DisruptionKind } from '../api';

/** A disruption to draw: road tiles for roadblocks and closures, a building for construction. */
export interface MapMark {
  kind: DisruptionKind;
  tiles: number[];
  /** Drawn faded when false (e.g. not active at the viewer's tick). */
  active: boolean;
}

export interface MapDot {
  tile: number;
  color: string;
  /** Matched against `highlight` (the viewer uses agent ids). */
  id?: number;
}

interface Props {
  map: CityMap;
  marks?: MapMark[];
  dots?: MapDot[];
  /** The id of a dot to ring and draw on top of the others. */
  highlight?: number | null;
  onTileClick?: (tile: number) => void;
  onDotClick?: (id: number) => void;
  label: string;
}

const CELL = 16;
const DOT_HIT = CELL * 0.9;

function cssVar(el: Element, name: string): string {
  return getComputedStyle(el).getPropertyValue(name).trim();
}

// Offsets inside a tile so agents sharing a tile stay visible (up to nine distinct spots).
const SPOTS: [number, number][] = [
  [0.5, 0.5], [0.25, 0.25], [0.75, 0.75], [0.75, 0.25], [0.25, 0.75],
  [0.5, 0.22], [0.5, 0.78], [0.22, 0.5], [0.78, 0.5],
];

export default function MapCanvas({
  map,
  marks = [],
  dots = [],
  highlight = null,
  onTileClick,
  onDotClick,
  label,
}: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const drawnDots = useRef<{ id: number; x: number; y: number }[]>([]);

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const w = map.width * CELL;
    const h = map.height * CELL;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const road = cssVar(canvas, '--map-road');
    const building = cssVar(canvas, '--map-building');
    const blockColor = cssVar(canvas, '--mark-block');
    const buildColor = cssVar(canvas, '--mark-construction');
    const surface = cssVar(canvas, '--map-surface');
    const accent = cssVar(canvas, '--accent');

    ctx.fillStyle = surface;
    ctx.fillRect(0, 0, w, h);

    for (let i = 0; i < map.tiles.length; i++) {
      const x = (i % map.width) * CELL;
      const y = Math.floor(i / map.width) * CELL;
      if (map.tiles[i] === TILE_ROAD) {
        ctx.fillStyle = road;
        ctx.fillRect(x + 1, y + 1, CELL - 2, CELL - 2);
      } else if (map.tiles[i] === TILE_BUILDING) {
        ctx.fillStyle = building;
        ctx.fillRect(x + 3, y + 3, CELL - 6, CELL - 6);
      }
    }

    for (const mark of marks) {
      ctx.globalAlpha = mark.active ? 1 : 0.35;
      for (const tile of mark.tiles) {
        const x = (tile % map.width) * CELL;
        const y = Math.floor(tile / map.width) * CELL;
        if (mark.kind === 'construction') {
          ctx.fillStyle = buildColor;
          ctx.fillRect(x + 1, y + 1, CELL - 2, CELL - 2);
          ctx.strokeStyle = surface;
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.moveTo(x + 4, y + CELL - 4);
          ctx.lineTo(x + CELL - 4, y + 4);
          ctx.stroke();
        } else {
          ctx.strokeStyle = blockColor;
          ctx.lineWidth = 2.5;
          ctx.beginPath();
          ctx.moveTo(x + 3, y + 3);
          ctx.lineTo(x + CELL - 3, y + CELL - 3);
          ctx.moveTo(x + CELL - 3, y + 3);
          ctx.lineTo(x + 3, y + CELL - 3);
          ctx.stroke();
        }
      }
    }
    ctx.globalAlpha = 1;

    const seen = new Map<number, number>();
    const positions: { id: number; x: number; y: number }[] = [];
    let ringed: { x: number; y: number; color: string } | null = null;
    for (const dot of dots) {
      const n = seen.get(dot.tile) ?? 0;
      seen.set(dot.tile, n + 1);
      const [ox, oy] = SPOTS[n % SPOTS.length];
      const x = (dot.tile % map.width) * CELL + ox * CELL;
      const y = Math.floor(dot.tile / map.width) * CELL + oy * CELL;
      if (dot.id !== undefined) positions.push({ id: dot.id, x, y });
      if (highlight !== null && dot.id === highlight) ringed = { x, y, color: dot.color };
      ctx.beginPath();
      ctx.arc(x, y, 3.2, 0, Math.PI * 2);
      ctx.fillStyle = dot.color;
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = surface;
      ctx.stroke();
    }
    drawnDots.current = positions;
    if (ringed) {
      ctx.beginPath();
      ctx.arc(ringed.x, ringed.y, 4.5, 0, Math.PI * 2);
      ctx.fillStyle = ringed.color;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = surface;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(ringed.x, ringed.y, 7.5, 0, Math.PI * 2);
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = accent;
      ctx.stroke();
    }
  }, [map, marks, dots, highlight]);

  useEffect(() => {
    draw();
  }, [draw]);

  // Redraw when the colour scheme changes, since colours come from CSS variables.
  useEffect(() => {
    const query = window.matchMedia('(prefers-color-scheme: dark)');
    query.addEventListener('change', draw);
    return () => query.removeEventListener('change', draw);
  }, [draw]);

  function handleClick(event: MouseEvent<HTMLCanvasElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const fx = (event.clientX - rect.left) / rect.width;
    const fy = (event.clientY - rect.top) / rect.height;
    if (onDotClick) {
      const px = fx * map.width * CELL;
      const py = fy * map.height * CELL;
      let nearest: { id: number; distance: number } | null = null;
      for (const dot of drawnDots.current) {
        const distance = Math.hypot(dot.x - px, dot.y - py);
        if (distance <= DOT_HIT && (!nearest || distance < nearest.distance)) nearest = { id: dot.id, distance };
      }
      if (nearest) onDotClick(nearest.id);
    }
    if (!onTileClick) return;
    const x = Math.floor(fx * map.width);
    const y = Math.floor(fy * map.height);
    if (x < 0 || y < 0 || x >= map.width || y >= map.height) return;
    onTileClick(y * map.width + x);
  }

  const className = onTileClick ? 'map-canvas clickable' : onDotClick ? 'map-canvas dots' : 'map-canvas';

  return (
    <canvas
      ref={canvasRef}
      className={className}
      style={{ aspectRatio: `${map.width} / ${map.height}` }}
      onClick={handleClick}
      role="img"
      aria-label={label}
    />
  );
}
