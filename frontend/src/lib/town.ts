// Painting the town on a canvas: shared by the run viewer and the New run editor.
import { TILE_ROAD, type CityMap, type ConfigDisruption, type Place } from '../api';
import { stepColour, token } from './colour';
import { heatStep, upsetStep } from './upset';
import { board, diamond, numberTag, roundel, type SignState } from './draw';
import { placesById, slowTiles, xyOf } from './geometry';
import { drawPlace, terraceOf } from './buildings';
import { stretchesOf, type Stretch } from './names';
import { roadChains, roadNeighbours, roundabouts, type Chain } from './roads';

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
/** Size a canvas's buffer for the screen's pixel density (at least `minDpr`) and draw in CSS pixels. */
export function prepCanvas(canvas: HTMLCanvasElement, w: number, h: number, minDpr = 1): CanvasRenderingContext2D {
  const dpr = Math.max(minDpr, window.devicePixelRatio || 1);
  if (canvas.width !== Math.round(w * dpr)) canvas.width = Math.round(w * dpr);
  if (canvas.height !== Math.round(h * dpr)) canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d')!;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return ctx;
}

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
    ground: token('--cell-ground'),
    road: token('--road'),
    cell: token('--cell-line'),
    hair: token('--hair'),
    tree: token('--tree'),
    action: token('--map-action'),
    reach: token('--reach'),
    ink: token('--map-ink'),
    yellow: token('--yellow'),
    red: token('--red'),
    kind: {
      home: token('--k-home'),
      work: token('--k-work'),
      shop: token('--k-shop'),
      civic: token('--k-civic'),
      park: token('--k-park'),
    } as Record<string, string>,
  };
}
export type Palette = ReturnType<typeof palette>;

export interface TownOpts {
  /** Each home's upset (place id to 0-1), ringed in steps. */
  homeUpset?: Map<number, number>;
  /** Steps residents lost on each road tile this quarter-day (see streetHeat). */
  heat?: Map<number, number>;
  /** Round the bends of the roads; false draws sharp right-angle turns. Default: round, unless the map is a square plan (isSquare). */
  curves?: boolean;
}

/** The square plans have no stepped corner: no two bends sit side by side. Read off the roads, so every
 *  caller draws a stored run's town the way its plan was meant to look. */
const squareOf = new WeakMap<CityMap, boolean>();
export function isSquare(map: CityMap): boolean {
  let s = squareOf.get(map);
  if (s === undefined) {
    const W = map.width;
    const road = (t: number) => map.tiles[t] === TILE_ROAD;
    const bend = (t: number) => {
      const x = t % W;
      const n = [road(t - W), road(t + W), x > 0 && road(t - 1), x < W - 1 && road(t + 1)];
      return road(t) && n.filter(Boolean).length === 2 && !(n[0] && n[1]) && !(n[2] && n[3]);
    };
    s = true;
    for (let t = 0; t < map.tiles.length && s; t++) if (bend(t) && (bend(t + 1) || bend(t + W))) s = false;
    squareOf.set(map, s);
  }
  return s;
}

const byId = new WeakMap<CityMap, Map<number, Place>>();
/** placesById, once per map: the town is redrawn every frame while playing. */
function placesOf(map: CityMap): Map<number, Place> {
  let m = byId.get(map);
  if (!m) byId.set(map, (m = placesById(map)));
  return m;
}

const roadsOf = new WeakMap<CityMap, { chains: Chain[]; rings: ReturnType<typeof roundabouts> }>();

/** Roads as smooth strokes through tile centres, clipped to the road cells: a hairline edge pass then a white
 *  fill pass over every chain, so junctions merge; roundabouts as rings round a planted island; lane dashes on longer chains. */
function drawRoads(ctx: CanvasRenderingContext2D, map: CityMap, v: View, P: Palette, curves: boolean): void {
  const { ox, oy, ts } = v;
  const W = map.width;
  let r = roadsOf.get(map);
  if (!r) roadsOf.set(map, (r = { chains: roadChains(map), rings: roundabouts(map) }));
  const at = (t: number): [number, number] => [ox + ((t % W) + 0.5) * ts, oy + (Math.floor(t / W) + 0.5) * ts];
  const mid = (a: [number, number], b: [number, number]): [number, number] => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const junction = (t: number) => roadNeighbours(map, t).length > 2;
  // Through tile centres, rounding each corner through the midpoints; trim (chains of 3+ tiles only) drops half a tile at junction ends.
  const trace = (c: Chain, trim: boolean) => {
    const p = c.tiles.map(at);
    const n = p.length;
    if (c.closed) {
      if (!curves) {
        ctx.moveTo(...p[0]);
        for (let i = 1; i <= n; i++) ctx.lineTo(...p[i % n]);
        return;
      }
      ctx.moveTo(...mid(p[0], p[1]));
      for (let i = 1; i <= n; i++) ctx.quadraticCurveTo(...p[i % n], ...mid(p[i % n], p[(i + 1) % n]));
      return;
    }
    ctx.moveTo(...(trim && junction(c.tiles[0]) ? mid(p[0], p[1]) : p[0]));
    for (let i = 1; i < n - 1; i++) {
      if (curves) ctx.quadraticCurveTo(...p[i], ...mid(p[i], p[i + 1]));
      else ctx.lineTo(...p[i]);
    }
    if (!(trim && junction(c.tiles[n - 1]))) ctx.lineTo(...p[n - 1]);
  };
  const strokeAll = (colour: string, width: number) => {
    ctx.strokeStyle = colour;
    ctx.lineWidth = width;
    ctx.beginPath();
    for (const c of r.chains) trace(c, false);
    ctx.stroke();
  };
  ctx.save();
  ctx.beginPath();
  for (let t = 0; t < map.tiles.length; t++) if (map.tiles[t] === TILE_ROAD) ctx.rect(ox + (t % W) * ts, oy + Math.floor(t / W) * ts, ts, ts);
  ctx.clip();
  ctx.lineCap = 'round';
  ctx.lineJoin = curves ? 'round' : 'miter';
  strokeAll(P.hair, ts * 0.86);
  strokeAll(P.road, ts * 0.74);
  for (const { cx, cy, r: rr } of r.rings) {
    ctx.beginPath();
    ctx.arc(ox + cx * ts, oy + cy * ts, rr * ts, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.strokeStyle = P.ink;
  ctx.globalAlpha = 0.22;
  ctx.lineWidth = Math.max(1, ts * 0.05);
  ctx.lineCap = 'butt';
  ctx.setLineDash([ts * 0.28, ts * 0.32]);
  ctx.beginPath();
  for (const c of r.chains) if (c.tiles.length >= 4) trace(c, true);
  ctx.stroke();
  ctx.restore();
  for (const { cx, cy, r: rr } of r.rings) {
    ctx.fillStyle = P.kind.park;
    ctx.beginPath();
    ctx.arc(ox + cx * ts, oy + cy * ts, (rr - 0.45) * ts, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = P.tree;
    ctx.beginPath();
    ctx.arc(ox + cx * ts, oy + cy * ts, (rr - 0.45) * ts * 0.5, 0, Math.PI * 2);
    ctx.fill();
  }
}

/** The town as its tile grid: every cell filled flat (ground, or a slight tint for the kind of building on it),
 *  roads drawn within their cells, each building drawn top-down inside its own cell, a thin line round every cell,
 *  a dark border round the whole rectangle, the street heat where a lot of time was lost, and homes outlined
 *  warmer and thicker the more upset. */
export function drawTown(ctx: CanvasRenderingContext2D, map: CityMap, v: View, w: number, h: number, P: Palette, opts?: TownOpts): void {
  const { ox, oy, ts } = v;
  const W = map.width;
  const H = map.height;
  const places = placesOf(map);
  const kindAt = new Map([...places.values()].map((p) => [p.building, p.kind]));
  ctx.clearRect(0, 0, w, h);
  for (let t = 0; t < map.tiles.length; t++) {
    const k = kindAt.get(t);
    ctx.fillStyle = k ? P.kind[k] : P.ground;
    ctx.fillRect(ox + (t % W) * ts, oy + Math.floor(t / W) * ts, ts, ts);
  }
  drawRoads(ctx, map, v, P, opts?.curves ?? !isSquare(map));
  for (const p of map.places) {
    ctx.save();
    ctx.beginPath();
    ctx.rect(ox + (p.building % W) * ts, oy + Math.floor(p.building / W) * ts, ts, ts);
    ctx.clip(); // each drawing stays inside its own cell
    const u = opts?.homeUpset?.get(p.place_id);
    const step = u === undefined ? 0 : upsetStep(u);
    drawPlace(ctx, map, v, p, p.kind === 'home' ? terraceOf(map, p.place_id) : null, step ? stepColour(step) : undefined);
    ctx.restore();
  }
  ctx.save();
  ctx.strokeStyle = P.cell;
  ctx.lineWidth = Math.min(0.75, ts * 0.07); // hairline on the small previews, so lines never swamp the cells
  ctx.beginPath();
  for (let x = 1; x < W; x++) {
    ctx.moveTo(ox + x * ts, oy);
    ctx.lineTo(ox + x * ts, oy + H * ts);
  }
  for (let y = 1; y < H; y++) {
    ctx.moveTo(ox, oy + y * ts);
    ctx.lineTo(ox + W * ts, oy + y * ts);
  }
  ctx.stroke();
  // street heat: a thin cool line, only where a lot of time was lost (warm colours mean upset only)
  const heat = opts?.heat;
  if (heat?.size) {
    const at = (t: number): [number, number] => [ox + ((t % W) + 0.5) * ts, oy + (Math.floor(t / W) + 0.5) * ts];
    // traffic on the road: amber, orange, red by steps lost, wider as it gets worse
    ctx.lineCap = 'round';
    ctx.globalAlpha = 0.85;
    for (const step of [1, 2, 3] as const) {
      ctx.strokeStyle = token(['--yellow', '--orange', '--red'][step - 1]);
      ctx.lineWidth = Math.max(1.5 + step * 0.5, ts * (0.12 + step * 0.06));
      ctx.beginPath();
      for (const [t, n] of heat) {
        if (heatStep(n) !== step) continue;
        const c = at(t);
        const nbs = roadNeighbours(map, t);
        if (!nbs.length) ctx.arc(c[0], c[1], ts * 0.07, 0, Math.PI * 2);
        for (const nb of nbs) {
          const m = at(nb);
          ctx.moveTo(...c);
          ctx.lineTo((c[0] + m[0]) / 2, (c[1] + m[1]) / 2);
        }
      }
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }
  // upset homes: an outline inside the cell, thicker as well as warmer, so upset never rests on colour alone
  for (const p of map.places) {
    const u = opts?.homeUpset?.get(p.place_id);
    const step = u === undefined ? 0 : upsetStep(u);
    if (!step) continue;
    const lw = Math.min(ts * 0.3, Math.max(1.5 + step * 0.75, ts * 0.05 * (step + 1)));
    ctx.lineWidth = lw;
    ctx.strokeStyle = stepColour(step as 1 | 2 | 3 | 4);
    ctx.strokeRect(ox + (p.building % W) * ts + lw / 2, oy + Math.floor(p.building / W) * ts + lw / 2, ts - lw, ts - lw);
  }
  ctx.strokeStyle = P.ink;
  ctx.lineWidth = 1.5;
  ctx.strokeRect(ox, oy, W * ts, H * ts);
  ctx.restore();
}

/** The ground a disruption covers, hatched in the reach colour (warm colours on the ground mean upset only): construction's
 *  slowed roads and site, a closure's road. */
export function drawAreas(
  ctx: CanvasRenderingContext2D,
  map: CityMap,
  v: View,
  P: Palette,
  list: ConfigDisruption[],
  places: Map<number, Place>,
): void {
  if (!list.length) return;
  const { ox, oy, ts } = v;
  const g = ts * 0.07;
  const tile = (t: number, inset = 0) => {
    const [x, y] = xyOf(map, t);
    ctx.rect(ox + x * ts + inset, oy + y * ts + inset, ts - 2 * inset, ts - 2 * inset);
  };
  ctx.beginPath();
  for (const d of list) {
    if (d.kind === 'construction') {
      const p = d.place_id != null ? places.get(d.place_id) : undefined;
      if (!p) continue;
      for (const t of slowTiles(map, p.building, d.severity)) tile(t);
      tile(p.building, g);
    } else if (d.kind === 'road_closure') for (const t of d.tiles ?? []) tile(t);
  }
  ctx.save();
  ctx.clip();
  // 45° lines 4 px apart, laid from the canvas corner so neighbouring tiles' hatching meets
  const { width, height } = ctx.canvas;
  const span = width + height;
  const gap = 4 * Math.SQRT2;
  ctx.strokeStyle = P.reach;
  ctx.globalAlpha = 0.7;
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let c = 0; c < span; c += gap) {
    ctx.moveTo(c, 0);
    ctx.lineTo(c - span, span);
  }
  ctx.stroke();
  ctx.restore();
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
    // a sign goes up only when its disruption starts
    if (st === 'soon') return null;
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

const stretchesByMap = new WeakMap<CityMap, { name: string; stretches: Stretch[] }[]>();

/** A box on the canvas: left, top, right, bottom. */
export type Box = [number, number, number, number];
const hit = (a: Box, b: Box) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

/** What each sign paints, as boxes (the sizes drawSigns uses), so names can keep clear of them. */
export function signBoxes(map: CityMap, v: View, list: ConfigDisruption[], places: Map<number, Place>, numbered = false): Box[] {
  const { ox, oy, ts } = v;
  const c = (t: number): [number, number] => [ox + ((t % map.width) + 0.5) * ts, oy + (Math.floor(t / map.width) + 0.5) * ts];
  const around = (t: number, hw: number, hh: number, dx = 0, dy = 0): Box => {
    const [x, y] = c(t);
    return [x + dx - hw, y + dy - hh, x + dx + hw, y + dy + hh];
  };
  const out: Box[] = [];
  for (const d of list) {
    const tiles = d.tiles ?? [];
    let tag: number | undefined;
    if (d.kind === 'construction') {
      const p = d.place_id != null ? places.get(d.place_id) : undefined;
      // a ts*1.05 square turned 45 degrees reaches size/2*sqrt2 each way
      if (p) out.push(around(p.building, ts * 0.525 * Math.SQRT2, ts * 0.525 * Math.SQRT2));
      tag = p?.building;
    } else if (d.kind === 'roadblock') {
      if (tiles.length) out.push(around(tiles[0], ts * 0.8, ts * 0.36));
      tag = tiles[0];
    } else if (tiles.length > 1) {
      const a = xyOf(map, tiles[0]);
      const b = xyOf(map, tiles[tiles.length - 1]);
      const across = a[1] === b[1];
      const hw = (across ? 0.42 : 0.95) * ts / 2;
      const hh = (across ? 0.95 : 0.42) * ts / 2;
      const sx = Math.sign(b[0] - a[0]) * ts * 0.4;
      const sy = Math.sign(b[1] - a[1]) * ts * 0.4;
      out.push(around(tiles[0], hw, hh, -sx, -sy), around(tiles[tiles.length - 1], hw, hh, sx, sy), around(tiles[Math.floor(tiles.length / 2)], ts * 0.52, ts * 0.52));
      tag = tiles[Math.floor(tiles.length / 2)];
    }
    if (numbered && tag !== undefined) out.push(around(tag, 8, 8, ts * 0.75, -ts * 0.75));
  }
  return out;
}

/** Street names along a straight stretch of 4+ tiles (horizontal preferred, then longest; centred, vertical ones
 *  turned), then place names under their buildings. Skipped on small tiles. A name is only moved or dropped where
 *  its box would really overlap a sign (`signs`) or a name already drawn: a street tries its next stretch, a place
 *  tries just above its building, and places are taken in id order so the lower id keeps its name. */
export function drawNames(ctx: CanvasRenderingContext2D, map: CityMap, v: View, signs: Box[] = []): void {
  const { ox, oy, ts } = v;
  if (ts < 13) return;
  const P = palette();
  let streets = stretchesByMap.get(map);
  if (!streets) stretchesByMap.set(map, (streets = (map.streets ?? []).map((s) => ({ name: s.name, stretches: stretchesOf(map, s.tiles) }))));
  const taken: Box[] = [...signs];
  const free = (b: Box) => !taken.some((t) => hit(t, b));
  ctx.save();
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  ctx.font = `500 ${Math.max(12, Math.min(14, ts * 0.6))}px "Public Sans", sans-serif`;
  ctx.lineWidth = 3;
  ctx.strokeStyle = P.road;
  ctx.fillStyle = P.ink;
  for (const { name, stretches } of streets) {
    const len = ctx.measureText(name).width + 6;
    const at = (s: Stretch): [number, number] => [ox + (s.x + (s.across ? s.n / 2 : 0.5)) * ts, oy + (s.y + (s.across ? 0.5 : s.n / 2)) * ts];
    const box = (s: Stretch): Box => {
      const [x, y] = at(s);
      return s.across ? [x - len / 2, y - 8, x + len / 2, y + 8] : [x - 8, y - len / 2, x + 8, y + len / 2];
    };
    const st = stretches.find((s) => len <= s.n * ts && free(box(s)));
    if (!st) continue;
    taken.push(box(st));
    const [cx, cy] = at(st);
    ctx.save();
    ctx.translate(cx, cy);
    if (!st.across) ctx.rotate(-Math.PI / 2);
    ctx.globalAlpha = 0.75;
    ctx.strokeText(name, 0, 0);
    ctx.fillText(name, 0, 0);
    ctx.restore();
  }
  ctx.font = '500 12px "Public Sans", sans-serif';
  ctx.strokeStyle = P.ground;
  ctx.globalAlpha = 0.85;
  const W = map.width;
  for (const p of [...map.places].sort((a, b) => a.place_id - b.place_id)) {
    if (!p.name) continue;
    const hw = ctx.measureText(p.name).width / 2 + 3;
    const x = ox + ((p.building % W) + 0.5) * ts;
    const top = oy + Math.floor(p.building / W) * ts;
    const box = (y: number): Box => [x - hw, y - 7, x + hw, y + 7];
    // under the building, else above it, else one label is dropped rather than printed over another
    const y = [top + ts + 7, top - 7].find((yy) => free(box(yy)));
    if (y === undefined) continue;
    taken.push(box(y));
    ctx.strokeText(p.name, x, y);
    ctx.fillText(p.name, x, y);
  }
  ctx.restore();
}
