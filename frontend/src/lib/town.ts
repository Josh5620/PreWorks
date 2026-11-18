// Painting the town on a canvas: shared by the run viewer and the New run editor.
import type { CityMap, ConfigDisruption, Place } from '../api';
import { stepColour, token } from './colour';
import { upsetStep } from './upset';
import { board, diamond, numberTag, roundel, type SignState } from './draw';
import { slowTiles, xyOf } from './geometry';

export interface Insets {
  top: number;
  right: number;
  bottom: number;
  left: number;
}

/** Where the grid sits on the canvas: its top-left corner and the size of one tile. */
export interface View {
  ox: number;
  oy: number;
  ts: number;
}

/** The largest grid that fits between the insets, centred in that space. */
export function fitView(map: CityMap, w: number, h: number, insets: Insets): View {
  const aw = w - insets.left - insets.right;
  const ah = h - insets.top - insets.bottom;
  const ts = Math.max(6, Math.min(aw / map.width, ah / map.height));
  return { ox: insets.left + (aw - ts * map.width) / 2, oy: insets.top + (ah - ts * map.height) / 2, ts };
}

/** The tile under a point on the canvas, or null off the grid. */
export function tileAtPoint(map: CityMap, v: View, x: number, y: number): number | null {
  const tx = Math.floor((x - v.ox) / v.ts);
  const ty = Math.floor((y - v.oy) / v.ts);
  return tx >= 0 && ty >= 0 && tx < map.width && ty < map.height ? ty * map.width + tx : null;
}

export function palette() {
  return {
    ground: token('--ground'),
    road: token('--road'),
    lane: token('--hair'),
    action: token('--action'),
    ink: token('--ink'),
    orange: token('--orange'),
    yellow: token('--yellow'),
    red: token('--red'),
    tree: token('--tree'),
    kind: {
      home: token('--roof-1'),
      work: token('--flat-1'),
      shop: token('--flat-2'),
      civic: token('--roof-2'),
      park: token('--park'),
    } as Record<string, string>,
  };
}
export type Palette = ReturnType<typeof palette>;

export interface TownOpts {
  /** Each home's upset (place id to 0-1), tinting it in steps. */
  homeUpset?: Map<number, number>;
}

/** Ground, roads with dashed lanes, and buildings by kind, homes tinted by upset. */
export function drawTown(ctx: CanvasRenderingContext2D, map: CityMap, v: View, w: number, h: number, P: Palette, opts?: TownOpts): void {
  const { ox, oy, ts } = v;
  const W = map.width;
  const H = map.height;
  ctx.fillStyle = P.ground;
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = P.road;
  for (let y = 0; y < H; y += map.block) ctx.fillRect(ox, oy + y * ts, W * ts, ts);
  for (let x = 0; x < W; x += map.block) ctx.fillRect(ox + x * ts, oy, ts, H * ts);
  ctx.save();
  ctx.strokeStyle = P.lane;
  ctx.globalAlpha = 0.9;
  ctx.lineWidth = Math.max(1, ts * 0.06);
  ctx.setLineDash([ts * 0.34, ts * 0.3]);
  ctx.beginPath();
  for (let y = 0; y < H; y += map.block) {
    ctx.moveTo(ox + ts * 0.2, oy + (y + 0.5) * ts);
    ctx.lineTo(ox + (W - 0.2) * ts, oy + (y + 0.5) * ts);
  }
  for (let x = 0; x < W; x += map.block) {
    ctx.moveTo(ox + (x + 0.5) * ts, oy + ts * 0.2);
    ctx.lineTo(ox + (x + 0.5) * ts, oy + (H - 0.2) * ts);
  }
  ctx.stroke();
  ctx.restore();

  const g = ts * 0.07;
  for (const p of map.places) {
    const [x0, y0] = xyOf(map, p.building);
    const x = ox + x0 * ts + g;
    const y = oy + y0 * ts + g;
    const s = ts - g * 2;
    ctx.fillStyle = P.kind[p.kind] ?? P.kind.home;
    ctx.fillRect(x, y, s, s);
    const u = opts?.homeUpset?.get(p.place_id);
    const step = u === undefined ? 0 : upsetStep(u);
    if (step > 0) {
      ctx.save();
      ctx.globalAlpha = 0.3 + 0.12 * step;
      ctx.fillStyle = stepColour(step as 1 | 2 | 3 | 4);
      ctx.fillRect(x, y, s, s);
      ctx.restore();
    }
    if (p.kind === 'park') {
      ctx.fillStyle = P.tree;
      ctx.beginPath();
      ctx.arc(x + s / 2, y + s / 2, s * 0.22, 0, Math.PI * 2);
      ctx.fill();
    }
  }
}

/** The ground a disruption covers: construction's slowed roads and site in orange, a closure's road in yellow. */
export function drawAreas(
  ctx: CanvasRenderingContext2D,
  map: CityMap,
  v: View,
  P: Palette,
  list: ConfigDisruption[],
  places: Map<number, Place>,
): void {
  const { ox, oy, ts } = v;
  const g = ts * 0.07;
  for (const d of list) {
    ctx.save();
    if (d.kind === 'construction') {
      const p = d.place_id != null ? places.get(d.place_id) : undefined;
      if (p) {
        ctx.globalAlpha = 0.18;
        ctx.fillStyle = P.orange;
        for (const t of slowTiles(map, p.building, d.severity)) {
          const [x, y] = xyOf(map, t);
          ctx.fillRect(ox + x * ts, oy + y * ts, ts, ts);
        }
        const [bx, by] = xyOf(map, p.building);
        ctx.globalAlpha = 0.4;
        ctx.fillRect(ox + bx * ts + g, oy + by * ts + g, ts - 2 * g, ts - 2 * g);
      }
    } else if (d.kind === 'road_closure') {
      ctx.globalAlpha = 0.38;
      ctx.fillStyle = P.yellow;
      for (const t of d.tiles ?? []) {
        const [x, y] = xyOf(map, t);
        ctx.fillRect(ox + x * ts, oy + y * ts, ts, ts);
      }
    }
    ctx.restore();
  }
}

/** The tiles a disruption takes up: its road tiles, or construction's building. */
export function tilesOf(d: ConfigDisruption, places: Map<number, Place>): number[] {
  if (d.kind === 'construction') {
    const p = d.place_id != null ? places.get(d.place_id) : undefined;
    return p ? [p.building] : [];
  }
  return d.tiles ?? [];
}

/** Each disruption's sign (diamond, barrier boards and roundel, or roadblock board), with optional number tags.
 *  Returns where each sign sits, in canvas pixels. */
export function drawSigns(
  ctx: CanvasRenderingContext2D,
  map: CityMap,
  v: View,
  P: Palette,
  list: ConfigDisruption[],
  places: Map<number, Place>,
  stateOf: (d: ConfigDisruption) => SignState,
  numbered: boolean,
): ([number, number] | null)[] {
  const { ox, oy, ts } = v;
  const X = (x: number) => ox + (x + 0.5) * ts;
  const Y = (y: number) => oy + (y + 0.5) * ts;
  return list.map((d, idx) => {
    const st = stateOf(d);
    let at: [number, number] | null = null;
    if (d.kind === 'construction') {
      const p = d.place_id != null ? places.get(d.place_id) : undefined;
      if (!p) return null;
      at = xyOf(map, p.building);
      diamond(ctx, X(at[0]), Y(at[1]), ts * 1.05, st);
    } else if (d.kind === 'roadblock') {
      const t = d.tiles?.[0];
      if (t === undefined) return null;
      at = xyOf(map, t);
      board(ctx, X(at[0]), Y(at[1]), ts * 1.6, ts * 0.72, ['#ffffff', P.red], st);
    } else {
      const tiles = d.tiles ?? [];
      if (tiles.length < 2) return null;
      const a = xyOf(map, tiles[0]);
      const b = xyOf(map, tiles[tiles.length - 1]);
      const across = a[1] === b[1];
      const bw = across ? ts * 0.42 : ts * 0.95;
      const bh = across ? ts * 0.95 : ts * 0.42;
      const sx = Math.sign(b[0] - a[0]) || 0;
      const sy = Math.sign(b[1] - a[1]) || 0;
      board(ctx, X(a[0]) - sx * ts * 0.4, Y(a[1]) - sy * ts * 0.4, bw, bh, [P.yellow, P.ink], st);
      board(ctx, X(b[0]) + sx * ts * 0.4, Y(b[1]) + sy * ts * 0.4, bw, bh, [P.yellow, P.ink], st);
      at = xyOf(map, tiles[Math.floor(tiles.length / 2)]);
      roundel(ctx, X(at[0]), Y(at[1]), ts * 0.52, st);
    }
    if (numbered) numberTag(ctx, X(at[0]) + ts * 0.75, Y(at[1]) - ts * 0.75, idx + 1);
    return [X(at[0]), Y(at[1])];
  });
}
