// Buildings drawn top-down inside their own cell, like an illustrated site plan: roofs in a few muted looks.
import type { CityMap, Place } from '../api';
import { token } from './colour';
import { hash32, terraceRuns } from './lots';
import type { View } from './town';

type Rect = [number, number, number, number];


/** A building's footprint in canvas pixels: its tile inset by a tenth of a tile all round. */
function footprint(map: CityMap, v: View, tile: number): Rect {
  const i = v.ts * 0.1;
  return [v.ox + (tile % map.width) * v.ts + i, v.oy + Math.floor(tile / map.width) * v.ts + i, v.ts - 2 * i, v.ts - 2 * i];
}


/** The way the front faces, as a unit step towards the place's main entrance (south when it has none). */
function frontOf(map: CityMap, p: Place): [number, number] {
  const e = p.entrances[0];
  if (e === undefined) return [0, 1];
  const W = map.width;
  return [Math.sign((e % W) - (p.building % W)), Math.sign(Math.floor(e / W) - Math.floor(p.building / W))];
}



function outline(ctx: CanvasRenderingContext2D, [x, y, w, h]: Rect): void {
  ctx.save();
  ctx.globalAlpha = 0.35;
  ctx.strokeStyle = token('--map-ink');
  ctx.lineWidth = 1;
  ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
  ctx.restore();
}



interface Terrace {
  run: number[];
  /** The run goes along a row, not down a column. */
  byRow: boolean;
}
/** Each terraced home's run, once per map. */
const runsByPlace = new WeakMap<CityMap, Map<number, Terrace>>();
function runOf(map: CityMap, placeId: number): Terrace | undefined {
  let m = runsByPlace.get(map);
  if (!m) {
    const at = new Map(map.places.map((p) => [p.place_id, p.building]));
    m = new Map();
    for (const run of terraceRuns(map)) {
      const t: Terrace = { run, byRow: at.get(run[1])! - at.get(run[0])! === 1 };
      for (const id of run) m.set(id, t);
    }
    runsByPlace.set(map, m);
  }
  return m.get(placeId);
}

/** Where a home sits in its terrace, or null when it stands on its own. */
export function terraceOf(map: CityMap, placeId: number): 'start' | 'mid' | 'end' | null {
  const r = runOf(map, placeId)?.run;
  return !r ? null : r[0] === placeId ? 'start' : r[r.length - 1] === placeId ? 'end' : 'mid';
}

/** One place's building (or a park's paths and trees), its front towards its main entrance. */
export function drawPlace(ctx: CanvasRenderingContext2D, map: CityMap, v: View, place: Place, terrace: 'start' | 'mid' | 'end' | null, roofTint?: string, lift = 0): void {
  const { ts } = v;
  const [fx, fy] = frontOf(map, place);
  const fp = footprint(map, v, place.building);
  // A lifted block (the one picked in the map editor) has its roof raised by `lift` pixels over a longer wall and a wider shadow.
  const [x, groundY, w, h] = fp;
  const y = groundY - lift;
  const cx = x + w / 2;
  const cy = y + h / 2;
  ctx.save();

  // shortcut: flat silhouettes only (no roofs, panels, chimneys); restore from git for the detailed look
  if (place.kind === 'park') {
    if (lift) {
      ctx.fillStyle = 'rgba(40, 40, 30, 0.3)';
      ctx.beginPath();
      ctx.ellipse(cx + lift * 0.4, cy + lift + ts * 0.06, ts * 0.34, ts * 0.26, 0, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = token('--tree');
    ctx.beginPath();
    ctx.arc(cx, cy, ts * 0.3, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
    return;
  }
  const run = place.kind === 'home' && terrace ? runOf(map, place.place_id) : undefined;
  const fill =
    place.kind === 'home'
      ? token(['--roof-1', '--roof-2', '--roof-3'][hash32(run ? run.run[0] : place.place_id) % 3])
      : token(place.kind === 'work' ? '--flat-1' : place.kind === 'shop' ? '--flat-2' : '--civic');
  // raised block: a shadow falling down-right, the south wall below the roof, taller for work than for homes
  const wall = ts * (place.kind === 'home' ? 0.14 : place.kind === 'shop' ? 0.2 : 0.28);
  const roofH = h - wall;
  ctx.fillStyle = lift ? 'rgba(40, 40, 30, 0.34)' : 'rgba(40, 40, 30, 0.22)';
  ctx.fillRect(x + ts * 0.08 + lift * 0.5, groundY + ts * 0.08 + lift * 0.4, w, h);
  ctx.fillStyle = token('--wall');
  ctx.fillRect(x, y + roofH, w, wall + lift);
  if (place.kind !== 'home' && ts >= 14) {
    // a row of windows along the wall
    ctx.fillStyle = token('--window');
    const n = 3;
    const ww = w / (n * 2 + 1);
    for (let i = 0; i < n; i++) ctx.fillRect(x + ww * (i * 2 + 1), y + roofH + wall * 0.25, ww, wall * 0.5);
  }
  ctx.fillStyle = roofTint ?? fill;
  ctx.fillRect(x, y, w, roofH);
  ctx.fillStyle = 'rgba(255, 255, 255, 0.35)';
  ctx.fillRect(x, y, w, Math.max(1, ts * 0.06));
  if (place.kind === 'shop') {
    // awning on the roof's front edge, so shops still read apart from work
    const a = ts * 0.14;
    ctx.fillStyle = token('--roof-1');
    if (fy > 0) ctx.fillRect(x, y + roofH - a, w, a);
    else if (fy < 0) ctx.fillRect(x, y, w, a);
    else if (fx > 0) ctx.fillRect(x + w - a, y, a, roofH);
    else ctx.fillRect(x, y, a, roofH);
  }
  outline(ctx, [x, y, w, h]);
  ctx.restore();
}

