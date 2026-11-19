// Buildings and their grounds, drawn like an illustrated site plan: roofs in a few looks, gardens and yards round them.
import type { CityMap, Place } from '../api';
import { token } from './colour';
import { hash32, lotsOf, terraceRuns, variantOf } from './lots';
import type { View } from './town';

type Rect = [number, number, number, number];
type Side = 'n' | 'e' | 's' | 'w';

/** Touches (chimneys, panels, cars, paths) only where a tile is big enough to show them. */
const TOUCH_TS = 12;
/** Roof faces lit from the top left. */
const LIGHT: Record<Side, number> = { n: 1.08, e: 0.96, s: 0.92, w: 1 };

/** A building's footprint in canvas pixels: its tile inset by a tenth of a tile all round. */
export function footprint(map: CityMap, v: View, tile: number): Rect {
  const i = v.ts * 0.1;
  return [v.ox + (tile % map.width) * v.ts + i, v.oy + Math.floor(tile / map.width) * v.ts + i, v.ts - 2 * i, v.ts - 2 * i];
}

function shade(hex: string, f: number): string {
  const h = hex.replace('#', '');
  const c = [0, 2, 4].map((k) => Math.min(255, Math.round(parseInt(h.slice(k, k + 2), 16) * f)));
  return `rgb(${c.join(',')})`;
}

/** The way the front faces, as a unit step towards the place's main entrance (south when it has none). */
function frontOf(map: CityMap, p: Place): [number, number] {
  const e = p.entrances[0];
  if (e === undefined) return [0, 1];
  const W = map.width;
  return [Math.sign((e % W) - (p.building % W)), Math.sign(Math.floor(e / W) - Math.floor(p.building / W))];
}

function poly(ctx: CanvasRenderingContext2D, fill: string, pts: number[]): void {
  ctx.fillStyle = fill;
  ctx.beginPath();
  ctx.moveTo(pts[0], pts[1]);
  for (let i = 2; i < pts.length; i += 2) ctx.lineTo(pts[i], pts[i + 1]);
  ctx.closePath();
  ctx.fill();
}

function line(ctx: CanvasRenderingContext2D, colour: string, width: number, pts: number[]): void {
  ctx.strokeStyle = colour;
  ctx.lineWidth = width;
  ctx.beginPath();
  for (let i = 0; i < pts.length; i += 4) {
    ctx.moveTo(pts[i], pts[i + 1]);
    ctx.lineTo(pts[i + 2], pts[i + 3]);
  }
  ctx.stroke();
}

function outline(ctx: CanvasRenderingContext2D, [x, y, w, h]: Rect): void {
  ctx.save();
  ctx.globalAlpha = 0.35;
  ctx.strokeStyle = token('--ink');
  ctx.lineWidth = 1;
  ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
  ctx.restore();
}

/** A hipped roof: four faces up to a short ridge running along (horizontal) or across the rect. */
function hipped(ctx: CanvasRenderingContext2D, roof: string, [x, y, w, h]: Rect, along: boolean): void {
  const d = Math.min(w, h) * 0.38;
  const cx = x + w / 2;
  const cy = y + h / 2;
  if (along) {
    poly(ctx, shade(roof, LIGHT.n), [x, y, x + w, y, x + w - d, cy, x + d, cy]);
    poly(ctx, shade(roof, LIGHT.s), [x, y + h, x + w, y + h, x + w - d, cy, x + d, cy]);
    poly(ctx, shade(roof, LIGHT.w), [x, y, x + d, cy, x, y + h]);
    poly(ctx, shade(roof, LIGHT.e), [x + w, y, x + w - d, cy, x + w, y + h]);
    line(ctx, shade(roof, 0.8), 1, [x + d, cy, x + w - d, cy, x, y, x + d, cy, x, y + h, x + d, cy, x + w, y, x + w - d, cy, x + w, y + h, x + w - d, cy]);
  } else {
    poly(ctx, shade(roof, LIGHT.w), [x, y, x, y + h, cx, y + h - d, cx, y + d]);
    poly(ctx, shade(roof, LIGHT.e), [x + w, y, x + w, y + h, cx, y + h - d, cx, y + d]);
    poly(ctx, shade(roof, LIGHT.n), [x, y, cx, y + d, x + w, y]);
    poly(ctx, shade(roof, LIGHT.s), [x, y + h, cx, y + h - d, x + w, y + h]);
    line(ctx, shade(roof, 0.8), 1, [cx, y + d, cx, y + h - d, x, y, cx, y + d, x + w, y, cx, y + d, x, y + h, cx, y + h - d, x + w, y + h, cx, y + h - d]);
  }
}

/** A gable roof: two faces meeting at a ridge along (horizontal) or across the rect. */
function gable(ctx: CanvasRenderingContext2D, roof: string, [x, y, w, h]: Rect, along: boolean): void {
  if (along) {
    poly(ctx, shade(roof, LIGHT.n), [x, y, x + w, y, x + w, y + h / 2, x, y + h / 2]);
    poly(ctx, shade(roof, LIGHT.s), [x, y + h / 2, x + w, y + h / 2, x + w, y + h, x, y + h]);
    line(ctx, shade(roof, 0.8), 1, [x, y + h / 2, x + w, y + h / 2]);
  } else {
    poly(ctx, shade(roof, LIGHT.w), [x, y, x + w / 2, y, x + w / 2, y + h, x, y + h]);
    poly(ctx, shade(roof, LIGHT.e), [x + w / 2, y, x + w, y, x + w, y + h, x + w / 2, y + h]);
    line(ctx, shade(roof, 0.8), 1, [x + w / 2, y, x + w / 2, y + h]);
  }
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

/** A home's upset ring (stroke centre line, for a ring lw wide): its roof outset 0.06 tile; a terraced home's
 *  roof reaches its party walls, so there the ring keeps inside its own tile and neighbours read as separate homes. */
export function ringOf(map: CityMap, v: View, place: Place, terrace: 'start' | 'mid' | 'end' | null, lw: number): Rect {
  const [x, y, w, h] = footprint(map, v, place.building);
  const o = v.ts * 0.06;
  let [x0, y0, x1, y1] = [x - o, y - o, x + w + o, y + h + o];
  const run = terrace ? runOf(map, place.place_id) : undefined;
  if (run) {
    const inner = v.ts * 0.1 - lw / 2 - 0.5; // from the footprint to just inside the tile edge
    if (run.byRow) {
      if (terrace !== 'start') x0 = x - inner;
      if (terrace !== 'end') x1 = x + w + inner;
    } else {
      if (terrace !== 'start') y0 = y - inner;
      if (terrace !== 'end') y1 = y + h + inner;
    }
  }
  return [x0, y0, x1 - x0, y1 - y0];
}

/** The place's own ground next to its building, sides along the frontage first, then (unless sides only) behind. */
function lotBeside(map: CityMap, p: Place, [fx, fy]: [number, number], sidesOnly = false): number | null {
  const lots = lotsOf(map);
  const W = map.width;
  const x = p.building % W;
  for (const [dx, dy] of [[fy, -fx], [-fy, fx], [-fx, -fy]].slice(0, sidesOnly ? 2 : 3)) {
    if (x + dx < 0 || x + dx >= W) continue;
    const t = p.building + dx + dy * W;
    if (t >= 0 && t < lots.length && lots[t] === p.place_id && map.tiles[t] !== 2) return t;
  }
  return null;
}

/** One place's building (or a park's paths and trees), its front towards its main entrance. */
export function drawPlace(ctx: CanvasRenderingContext2D, map: CityMap, v: View, place: Place, terrace: 'start' | 'mid' | 'end' | null): void {
  const { ts } = v;
  const [fx, fy] = frontOf(map, place);
  const fp = footprint(map, v, place.building);
  const [x, y, w, h] = fp;
  const cx = x + w / 2;
  const cy = y + h / 2;
  const along = fy !== 0; // ridge parallel to the front
  const H = hash32(place.place_id);
  const touch = ts >= TOUCH_TS;
  const ink = token('--ink');
  ctx.save();

  if (place.kind === 'park') {
    if (touch) {
      ctx.strokeStyle = token('--yard');
      ctx.lineWidth = ts * 0.12;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(cx + fx * ts * 0.5, cy + fy * ts * 0.5);
      ctx.quadraticCurveTo(cx + fy * ts * 0.35, cy - fx * ts * 0.35, cx - fx * ts * 0.5, cy - fy * ts * 0.5);
      ctx.stroke();
    }
    ctx.fillStyle = token('--tree');
    ctx.globalAlpha = 0.85;
    const n = 2 + (H % 3);
    for (let i = 0; i < n; i++) {
      const a = (i / n) * Math.PI * 2 + (H % 7);
      ctx.beginPath();
      ctx.arc(cx + Math.cos(a) * ts * 0.24, cy + Math.sin(a) * ts * 0.24, ts * 0.17, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
    return;
  }

  // paths from the door to the road, under the building
  const doors = place.kind === 'home' && !terrace && variantOf(place.place_id, 2) === 1 ? [-0.22, 0.22] : [0];
  if (touch && place.kind === 'home') {
    ctx.fillStyle = token('--yard');
    const p = ts * 0.06;
    for (const o of doors) {
      const dx = cx + o * w;
      const dy = cy + o * h;
      if (fy !== 0) ctx.fillRect(dx - p, fy > 0 ? y + h - 1 : y - ts * 0.17, 2 * p, ts * 0.17 + 1);
      else ctx.fillRect(fx > 0 ? x + w - 1 : x - ts * 0.17, dy - p, ts * 0.17 + 1, 2 * p);
    }
  }

  if (place.kind === 'home') {
    const run = terrace ? runOf(map, place.place_id) : undefined;
    const roof = token(['--roof-1', '--roof-2', '--roof-3'][hash32(run ? run.run[0] : place.place_id) % 3]);
    let back: Rect;
    if (run) {
      // one gable strip across the whole run, party walls at the tile edges
      const { byRow } = run;
      const i = ts * 0.1;
      const r: Rect = byRow
        ? [x - (terrace === 'start' ? 0 : i), y, w + (terrace === 'start' ? 0 : i) + (terrace === 'end' ? 0 : i), h]
        : [x, y - (terrace === 'start' ? 0 : i), w, h + (terrace === 'start' ? 0 : i) + (terrace === 'end' ? 0 : i)];
      gable(ctx, roof, r, byRow);
      if (terrace !== 'start') line(ctx, shade(roof, 0.7), 1, byRow ? [r[0], y, r[0], y + h] : [x, r[1], x + w, r[1]]);
      ctx.save();
      ctx.globalAlpha = 0.35;
      line(ctx, ink, 1, byRow ? [r[0], y + 0.5, r[0] + r[2], y + 0.5, r[0], y + h - 0.5, r[0] + r[2], y + h - 0.5] : [x + 0.5, r[1], x + 0.5, r[1] + r[3], x + w - 0.5, r[1], x + w - 0.5, r[1] + r[3]]);
      if (terrace === 'start') line(ctx, ink, 1, byRow ? [x + 0.5, y, x + 0.5, y + h] : [x, y + 0.5, x + w, y + 0.5]);
      if (terrace === 'end') line(ctx, ink, 1, byRow ? [x + w - 0.5, y, x + w - 0.5, y + h] : [x, y + h - 0.5, x + w, y + h - 0.5]);
      ctx.restore();
    } else if (variantOf(place.place_id, 2) === 0) {
      hipped(ctx, roof, fp, along);
      outline(ctx, fp);
    } else {
      gable(ctx, roof, fp, along);
      line(ctx, shade(roof, 0.7), 1, along ? [cx, y, cx, y + h] : [x, cy, x + w, cy]);
      outline(ctx, fp);
    }
    // the back half of the roof, away from the road
    back = fx > 0 ? [x, y, w / 2, h] : fx < 0 ? [cx, y, w / 2, h] : fy > 0 ? [x, y, w, h / 2] : [x, cy, w, h / 2];
    if (touch && H & 8) {
      // solar panels on the back face
      const [bx, by, bw, bh] = back;
      const pw = bw * 0.5;
      const ph = bh * 0.5;
      const px = bx + (bw - pw) / 2;
      const py = by + (bh - ph) / 2;
      ctx.save();
      ctx.globalAlpha = 0.55;
      ctx.fillStyle = ink;
      ctx.fillRect(px, py, pw, ph);
      ctx.restore();
      ctx.strokeStyle = token('--hair');
      ctx.lineWidth = 0.5;
      ctx.strokeRect(px, py, pw, ph);
      line(ctx, token('--hair'), 0.5, along ? [px + pw / 3, py, px + pw / 3, py + ph, px + (2 * pw) / 3, py, px + (2 * pw) / 3, py + ph] : [px, py + ph / 3, px + pw, py + ph / 3, px, py + (2 * ph) / 3, px + pw, py + (2 * ph) / 3]);
    }
    if (touch && H & 4) {
      // a chimney on the ridge, towards one end
      const c = ts * 0.12;
      const off = ((H >> 5) & 1 ? 1 : -1) * w * 0.28;
      ctx.fillStyle = ink;
      if (along) ctx.fillRect(cx + off - c / 2, cy - c / 2, c, c);
      else ctx.fillRect(cx - c / 2, cy + off - c / 2, c, c);
    }
    const lot = touch && H & 16 ? lotBeside(map, place, [fx, fy], true) : null;
    if (lot !== null) {
      // a car in the drive, nose to the road
      const lx = v.ox + ((lot % map.width) + 0.5) * ts + fx * ts * 0.18;
      const ly = v.oy + (Math.floor(lot / map.width) + 0.5) * ts + fy * ts * 0.18;
      const [cw, ch] = fy !== 0 ? [ts * 0.24, ts * 0.42] : [ts * 0.42, ts * 0.24];
      ctx.fillStyle = token('--car');
      ctx.beginPath();
      ctx.roundRect(lx - cw / 2, ly - ch / 2, cw, ch, ts * 0.06);
      ctx.fill();
      ctx.globalAlpha = 0.3;
      ctx.strokeStyle = ink;
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  } else if (place.kind === 'work' || place.kind === 'shop') {
    const flat = token(place.kind === 'work' ? '--flat-1' : '--flat-2');
    ctx.fillStyle = flat;
    ctx.fillRect(x, y, w, h);
    const p = ts * 0.07;
    ctx.strokeStyle = token('--hair');
    ctx.lineWidth = 1;
    ctx.strokeRect(x + p, y + p, w - 2 * p, h - 2 * p); // parapet
    if (place.kind === 'shop') {
      // awning along the front
      const a = ts * 0.16;
      ctx.fillStyle = token('--roof-1');
      if (fy > 0) ctx.fillRect(x, y + h - a, w, a);
      else if (fy < 0) ctx.fillRect(x, y, w, a);
      else if (fx > 0) ctx.fillRect(x + w - a, y, a, h);
      else ctx.fillRect(x, y, a, h);
    } else if (variantOf(place.place_id, 2) === 0) {
      // two rooftop units
      const u = ts * 0.16;
      ctx.fillStyle = shade(flat, 0.82);
      for (const o of [-0.17, 0.17]) {
        const ux = along ? cx + o * w : cx;
        const uy = along ? cy : cy + o * h;
        ctx.fillRect(ux - u / 2, uy - u / 2, u, u);
      }
    } else {
      // a glazed stripe along the roof
      ctx.globalAlpha = 0.6;
      ctx.fillStyle = token('--paper');
      const s = ts * 0.14;
      if (along) ctx.fillRect(x + p * 2, cy - s / 2, w - p * 4, s);
      else ctx.fillRect(cx - s / 2, y + p * 2, s, h - p * 4);
      ctx.globalAlpha = 1;
    }
    outline(ctx, fp);
  } else {
    // civic: a paved forecourt with a flagpole beside it, under a hipped roof
    const lot = lotBeside(map, place, [fx, fy]);
    let pole: [number, number] = [cx + fx * w * 0.5, cy + fy * h * 0.5];
    if (lot !== null) {
      const lx = v.ox + (lot % map.width) * ts;
      const ly = v.oy + Math.floor(lot / map.width) * ts;
      const m = ts * 0.12;
      ctx.fillStyle = token('--yard');
      ctx.fillRect(lx + m, ly + m, ts - 2 * m, ts - 2 * m);
      ctx.strokeStyle = shade(token('--yard'), 0.86);
      ctx.lineWidth = 1;
      ctx.strokeRect(lx + m + 0.5, ly + m + 0.5, ts - 2 * m - 1, ts - 2 * m - 1);
      pole = [lx + ts / 2 + fx * ts * 0.25, ly + ts / 2 + fy * ts * 0.25];
    }
    hipped(ctx, token('--roof-2'), fp, along);
    outline(ctx, fp);
    if (touch) {
      ctx.fillStyle = ink;
      ctx.beginPath();
      ctx.arc(pole[0], pole[1], Math.max(1.5, ts * 0.05), 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.restore();
}

/** Every tile's ground by its owner: homes' gardens, yards for work, shops and civic, parkland; a hairline
 *  where owners meet, and a tree on some garden and park tiles. Buildings' own tiles get their ground too. */
export function drawLots(ctx: CanvasRenderingContext2D, map: CityMap, v: View, lots: Int32Array, places: Map<number, Place>): void {
  const { ox, oy, ts } = v;
  const W = map.width;
  const ground: Record<string, string> = { home: token('--garden'), park: token('--park') };
  const yard = token('--yard');
  const kindAt = (t: number) => places.get(lots[t])?.kind ?? 'home';
  for (let t = 0; t < lots.length; t++) {
    if (lots[t] < 0) continue;
    ctx.fillStyle = ground[kindAt(t)] ?? yard;
    // a hair over the tile edge so neighbouring fills meet without seams
    ctx.fillRect(ox + (t % W) * ts - 0.25, oy + Math.floor(t / W) * ts - 0.25, ts + 0.5, ts + 0.5);
  }
  ctx.save();
  ctx.strokeStyle = token('--hair');
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let t = 0; t < lots.length; t++) {
    if (lots[t] < 0) continue;
    const x = ox + (t % W) * ts;
    const y = oy + Math.floor(t / W) * ts;
    if (t % W < W - 1 && lots[t + 1] >= 0 && lots[t + 1] !== lots[t]) {
      ctx.moveTo(x + ts, y);
      ctx.lineTo(x + ts, y + ts);
    }
    if (t + W < lots.length && lots[t + W] >= 0 && lots[t + W] !== lots[t]) {
      ctx.moveTo(x, y + ts);
      ctx.lineTo(x + ts, y + ts);
    }
  }
  ctx.stroke();
  ctx.fillStyle = token('--tree');
  ctx.globalAlpha = 0.85;
  for (let t = 0; t < lots.length; t++) {
    if (lots[t] < 0 || map.tiles[t] === 2 || hash32(t) % 7 !== 0 || !(kindAt(t) in ground)) continue;
    const h = hash32(t);
    const j = (bits: number) => ((bits & 7) / 7 - 0.5) * ts * 0.24; // off-centre, so trees do not line up in rows
    ctx.beginPath();
    ctx.arc(ox + ((t % W) + 0.5) * ts + j(h >>> 8), oy + (Math.floor(t / W) + 0.5) * ts + j(h >>> 11), ts * 0.28, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}
