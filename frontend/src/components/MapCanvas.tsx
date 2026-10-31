import { useCallback, useEffect, useRef, type MouseEvent } from 'react';
import { TILE_BUILDING, TILE_ROAD, ZONE_NAMES, type CityMap, type DisruptionKind } from '../api';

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
  /** The index (0-100) of each zone, to shade zones by how upset they are. */
  zoneValues?: number[] | null;
  onTileClick?: (tile: number) => void;
  onDotClick?: (id: number) => void;
  label: string;
}

const CELL = 16;
const DOT_HIT = CELL * 0.9;
// The index at which a zone's shade is at its darkest.
const SHADE_FULL_AT = 50;

function cssVar(el: Element, name: string): string {
  return getComputedStyle(el).getPropertyValue(name).trim();
}

/** The zones' shade for an index value: the same scale as the legend's ramp. */
function shade(heat: string, value: number): string {
  const alpha = 0.05 + 0.5 * Math.max(0, Math.min(1, value / SHADE_FULL_AT));
  return `rgba(${heat}, ${alpha.toFixed(3)})`;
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
  zoneValues = null,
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

    const heat = cssVar(canvas, '--heat');
    const zoneColors = zoneValues
      ? zoneValues.map((v) => shade(heat, v))
      : [cssVar(canvas, '--zone-inner'), cssVar(canvas, '--zone-established'), cssVar(canvas, '--zone-outer')];
    const road = cssVar(canvas, '--map-road');
    const building = cssVar(canvas, '--map-building');
    const blockColor = cssVar(canvas, '--mark-block');
    const buildColor = cssVar(canvas, '--mark-construction');
    const surface = cssVar(canvas, '--map-surface');
    const accent = cssVar(canvas, '--accent');
    const text = cssVar(canvas, '--text');
    const muted = cssVar(canvas, '--muted');

    ctx.fillStyle = surface;
    ctx.fillRect(0, 0, w, h);

    for (let i = 0; i < map.tiles.length; i++) {
      const x = (i % map.width) * CELL;
      const y = Math.floor(i / map.width) * CELL;
      ctx.fillStyle = zoneColors[map.zones[i]] ?? surface;
      ctx.fillRect(x, y, CELL, CELL);
      if (map.tiles[i] === TILE_ROAD) {
        ctx.fillStyle = road;
        ctx.fillRect(x + 1, y + 1, CELL - 2, CELL - 2);
      } else if (map.tiles[i] === TILE_BUILDING) {
        ctx.fillStyle = building;
        ctx.fillRect(x + 3, y + 3, CELL - 6, CELL - 6);
      }
    }

    if (zoneValues) {
      // Outline the zones, the most upset one strongly, so its shape reads at a glance.
      const strongest = zoneValues.indexOf(Math.max(...zoneValues));
      const hasLead = zoneValues.some((v) => v !== zoneValues[strongest]);
      for (const lead of [false, true]) {
        ctx.beginPath();
        for (let i = 0; i < map.tiles.length; i++) {
          const zone = map.zones[i];
          const px = i % map.width;
          const py = Math.floor(i / map.width);
          const right = px + 1 < map.width ? map.zones[i + 1] : zone;
          const below = py + 1 < map.height ? map.zones[i + map.width] : zone;
          const isLead = (other: number) => hasLead && (zone === strongest || other === strongest);
          if (right !== zone && isLead(right) === lead) {
            ctx.moveTo((px + 1) * CELL, py * CELL);
            ctx.lineTo((px + 1) * CELL, (py + 1) * CELL);
          }
          if (below !== zone && isLead(below) === lead) {
            ctx.moveTo(px * CELL, (py + 1) * CELL);
            ctx.lineTo((px + 1) * CELL, (py + 1) * CELL);
          }
        }
        ctx.lineWidth = lead ? 2.5 : 1;
        ctx.strokeStyle = lead ? accent : muted;
        ctx.stroke();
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

    if (zoneValues) {
      // Each zone's name and value, at the top of the zone.
      ctx.font = '600 12px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.lineJoin = 'round';
      zoneValues.forEach((value, zone) => {
        const first = map.zones.indexOf(zone);
        if (first < 0) return;
        const row = Math.floor(first / map.width);
        let lastX = first % map.width;
        const firstX = lastX;
        for (let px = firstX; px < map.width && map.zones[row * map.width + px] === zone; px++) lastX = px;
        const name = ZONE_NAMES[zone] ?? '';
        const lx = ((firstX + lastX + 1) / 2) * CELL;
        const ly = row * CELL + CELL * 0.9;
        const words = `${name}: ${value.toFixed(0)}`;
        ctx.lineWidth = 3.5;
        ctx.strokeStyle = surface;
        ctx.strokeText(words, lx, ly);
        ctx.fillStyle = text;
        ctx.fillText(words, lx, ly);
      });
    }
  }, [map, marks, dots, highlight, zoneValues]);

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
