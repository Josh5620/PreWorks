// Shape numbers per tile, hashed from the tile number so the same town always looks the same.
import { TILE_ROAD, type CityMap, type Place } from '../../api';
import { placeAtTile, xyOf } from '../geometry';
import { PALETTE as P } from './palette';

export type PlaceKind = Place['kind'];

/** w: footprint width; h: wall height (civic: to the top of the walls); roof: height above h;
 *  face: grid step towards the road; trees: [x, z, scale] offsets from the tile centre. */
export interface Shape {
  kind: PlaceKind;
  w: number;
  h: number;
  roof: number;
  floors: number;
  face: [number, number];
  trees: [number, number, number][];
}

/** A stable 0..1 hash of a tile and a salt. */
export function rnd(i: number, s = 0): number {
  let h = (i * 374761393 + s * 668265263) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

export const DIRS: [number, number][] = [
  [1, 0],
  [-1, 0],
  [0, 1],
  [0, -1],
];

export const FLOOR_H = 0.2;
export const PARK_TREES = 5;

export function isRoadAt(map: CityMap, x: number, y: number): boolean {
  return x >= 0 && y >= 0 && x < map.width && y < map.height && map.tiles[y * map.width + x] === TILE_ROAD;
}

const cache = new WeakMap<CityMap, Map<number, Place>>();

export function shapeOf(map: CityMap, tile: number): Shape | null {
  if (map.tiles[tile] !== 2) return null;
  let at = cache.get(map);
  if (!at) cache.set(map, (at = placeAtTile(map)));
  return shapeFor(map, tile, at.get(tile)?.kind ?? 'home');
}

/** The shape a building of this kind would have on this tile (the editor's ghosts use it for tiles not yet built). */
export function shapeFor(map: CityMap, tile: number, kind: PlaceKind): Shape {
  const [x, y] = xyOf(map, tile);
  const face = DIRS.find(([dx, dy]) => isRoadAt(map, x + dx, y + dy)) ?? [0, 1];
  const s: Shape = { kind, w: 0, h: 0, roof: 0, floors: 1, face: [face[0], face[1]], trees: [] };
  if (kind === 'home') {
    s.w = 0.6 + rnd(tile, 1) * 0.12;
    s.h = 0.3 + rnd(tile, 2) * 0.18;
    s.roof = 0.22 + rnd(tile, 7) * 0.06;
  } else if (kind === 'work') {
    s.w = 0.7 + rnd(tile, 1) * 0.12;
    s.floors = 3 + Math.floor(rnd(tile, 2) * 6);
    s.h = s.floors * FLOOR_H;
    s.roof = 0.2; // roof slab, plant boxes and water tank
  } else if (kind === 'shop') {
    s.w = 0.8;
    s.h = 0.3 + rnd(tile, 2) * 0.08;
    s.roof = 0.14; // roof slab and shop sign
  } else if (kind === 'civic') {
    s.w = 0.66;
    s.h = 0.58; // plinth 0.1 + walls 0.48
    s.roof = 0.23; // dome
  } else {
    s.w = 0.96;
    s.h = 0.04;
    for (let k = 0; k < PARK_TREES; k++) s.trees.push([(rnd(tile, 10 + k) - 0.5) * 0.7, (rnd(tile, 20 + k) - 0.5) * 0.7, 1 + rnd(tile, 30 + k) * 0.5]);
  }
  return s;
}

/** Height of a tree of this scale: crown centre 0.26s plus its half-height 0.2s. */
export const treeTop = (scale: number) => 0.46 * scale;

/** The top of a building (a park's tallest tree). */
export function topOfShape(s: Shape): number {
  return s.kind === 'park' ? Math.max(s.h, ...s.trees.map((t) => treeTop(t[2]))) : s.h + s.roof;
}

export type Geo = 'box' | 'roof' | 'dome' | 'crown' | 'trunk' | 'cyl';
/** The drawn parts. geo: its geometry; cast: casts a shadow; pick: belongs to its tile's building when picking. */
export const PARTS = {
  lot: { geo: 'box', cast: false, pick: true },
  'wall-home': { geo: 'box', cast: true, pick: true },
  'wall-work': { geo: 'box', cast: true, pick: true },
  'wall-shop': { geo: 'box', cast: true, pick: true },
  'wall-civic': { geo: 'box', cast: true, pick: true },
  hip: { geo: 'roof', cast: true, pick: true },
  slab: { geo: 'box', cast: true, pick: true },
  band: { geo: 'box', cast: false, pick: true },
  awning: { geo: 'box', cast: true, pick: true },
  dome: { geo: 'dome', cast: true, pick: true },
  window: { geo: 'box', cast: false, pick: true },
  door: { geo: 'box', cast: false, pick: true },
  chimney: { geo: 'box', cast: true, pick: true },
  panel: { geo: 'box', cast: false, pick: true },
  plant: { geo: 'box', cast: true, pick: true },
  tank: { geo: 'cyl', cast: true, pick: true },
  sign: { geo: 'box', cast: true, pick: true },
  column: { geo: 'cyl', cast: true, pick: true },
  pole: { geo: 'cyl', cast: true, pick: true },
  flag: { geo: 'box', cast: false, pick: true },
  pad: { geo: 'box', cast: false, pick: true },
  bench: { geo: 'box', cast: true, pick: true },
  trunk: { geo: 'trunk', cast: true, pick: true },
  crown: { geo: 'crown', cast: true, pick: true },
  kerb: { geo: 'box', cast: false, pick: false },
  road: { geo: 'box', cast: false, pick: false },
  dash: { geo: 'box', cast: false, pick: false },
} satisfies Record<string, { geo: Geo; cast: boolean; pick: boolean }>;
export type Part = keyof typeof PARTS;
/** Parts drawn shiny, like glass. */
export const GLASS = new Set<Part>(['band', 'window', 'panel']);

/** Receives one part: colour, scale, offset from the tile centre, turn about y, then tilt about its own x. */
export type Emit = (part: Part, c: number, sx: number, sy: number, sz: number, ox: number, oy: number, oz: number, rotY?: number, rotX?: number) => void;

/** One of a list's colours, fixed by the tile. */
const pick = (list: readonly number[], tile: number, salt: number) => list[Math.floor(rnd(tile, salt) * list.length) % list.length];

/** A colour made lighter or darker by k, per channel. */
function shade(c: number, k: number): number {
  const ch = (n: number) => Math.min(255, Math.round(((c >> n) & 255) * k)) << n;
  return ch(16) | ch(8) | ch(0);
}

export function treeParts(b: Emit, x: number, z: number, s: number, seed: number): void {
  b('trunk', P.trunk, 0.05 * s, 0.14 * s, 0.05 * s, x, 0.07 * s, z);
  b('crown', shade(P.tree, 0.85 + rnd(seed, 3) * 0.3), 0.36 * s, 0.4 * s, 0.36 * s, x, 0.26 * s, z, rnd(seed, 9) * 6);
}

/** Trees on an empty tile: a row along the kerb beside a road, or now and then a clump away from roads. */
export function emptyTileTrees(map: CityMap, tile: number, b: Emit): void {
  const [x, y] = xyOf(map, tile);
  const by = DIRS.find(([dx, dy]) => isRoadAt(map, x + dx, y + dy));
  if (by) {
    const [dx, dy] = by;
    const n = rnd(tile, 8) < 0.55 ? 2 : 1;
    for (let k = 0; k < n; k++) {
      const along = n === 2 ? (k ? 0.22 : -0.22) : 0;
      treeParts(b, dx * 0.3 + (dy ? along : 0), dy * 0.3 + (dx ? along : 0), 0.85 + rnd(tile, 10 + k) * 0.35, tile + k);
    }
    if (rnd(tile, 30) < 0.4) treeParts(b, -dx * 0.2 + (rnd(tile, 31) - 0.5) * 0.3, -dy * 0.2 + (rnd(tile, 32) - 0.5) * 0.3, 1.1 + rnd(tile, 33) * 0.4, tile + 7);
  } else if (rnd(tile, 34) < 0.45) {
    const n = 1 + Math.floor(rnd(tile, 35) * 3);
    for (let k = 0; k < n; k++) treeParts(b, (rnd(tile, 40 + k) - 0.5) * 0.7, (rnd(tile, 50 + k) - 0.5) * 0.7, 0.9 + rnd(tile, 60 + k) * 0.6, tile + k * 3);
  }
}

/** Every part of one building (or park), as offsets from its tile centre. */
export function buildingParts(s: Shape, tile: number, b: Emit): void {
  if (s.kind === 'park') {
    b('pad', P.park, 0.96, 0.04, 0.96, 0, 0.02, 0);
    s.trees.forEach(([tx, tz, sc], n) => treeParts(b, tx, tz, sc, tile + n));
    b('bench', P.bench, 0.2, 0.04, 0.06, 0.2, 0.06, 0.3);
    return;
  }
  const { w, h, kind } = s;
  const wall: Part = `wall-${kind}`;
  const wc = pick(P.wall[kind], tile, 11);
  const rc = pick(P.roof[kind], tile, 12);
  // built facing local +z, then turned to face its road
  const turn = Math.atan2(s.face[0], s.face[1]);
  const [cos, sin] = [Math.cos(turn), Math.sin(turn)];
  const L = (part: Part, c: number, sx: number, sy: number, sz: number, lx: number, y: number, lz: number, tilt = 0) =>
    b(part, c, sx, sy, sz, lx * cos + lz * sin, y, -lx * sin + lz * cos, turn, tilt);
  const front = w / 2 + 0.004;
  b('lot', P.lot, 0.98, 0.024, 0.98, 0, 0.012, 0);
  if (kind === 'home') {
    L(wall, wc, w, h, w, 0, h / 2, 0);
    L('hip', rc, w * 1.08, s.roof, w * 1.08, 0, h + s.roof / 2, 0);
    L('door', P.door, 0.11, 0.18, 0.012, 0.1, 0.09, front);
    L('window', P.window, 0.12, 0.1, 0.012, -0.15, h * 0.6, front);
    for (const side of [-1, 1]) L('window', P.window, 0.012, 0.1, 0.13, side * front, h * 0.6, 0);
    for (const wx of [-0.12, 0.12]) L('window', P.window, 0.12, 0.1, 0.012, wx, h * 0.6, -front);
    L('chimney', P.chimney, 0.07, 0.2, 0.07, w * 0.22, h + s.roof * 0.55, -w * 0.18);
    // a solar panel laid on the front slope (the hip's half-width is 0.54 w)
    if (rnd(tile, 21) < 0.35) L('panel', P.panel, w * 0.34, 0.01, w * 0.26, 0, h + s.roof * (1 - 0.2 / 0.54) + 0.012, w * 0.2, Math.atan2(s.roof, w * 0.54));
  } else if (kind === 'work') {
    L(wall, wc, w, h, w, 0, h / 2, 0);
    for (let f = 0; f < s.floors; f++) L('band', P.glass, w + 0.01, FLOOR_H * 0.5, w + 0.01, 0, f * FLOOR_H + FLOOR_H * 0.55, 0);
    L('slab', rc, w + 0.03, 0.04, w + 0.03, 0, h + 0.02, 0);
    L('window', P.glass, 0.22, 0.16, 0.014, 0, 0.08, w / 2 + 0.008); // glass entrance
    L('plant', P.plant, 0.16, 0.1, 0.12, -0.14, h + 0.09, -0.12);
    L('plant', P.plant, 0.12, 0.08, 0.1, 0.16, h + 0.08, 0.1);
    L('tank', P.tank, 0.14, 0.16, 0.14, 0.16, h + 0.12, -0.16);
  } else if (kind === 'shop') {
    const aw = pick(P.awning, tile, 13);
    L(wall, wc, w, h, w, 0, h / 2, 0);
    L('slab', rc, w + 0.04, 0.04, w + 0.04, 0, h + 0.02, 0);
    L('awning', aw, w * 0.92, 0.025, 0.2, 0, h * 0.62, w / 2 + 0.09, 0.25);
    L('window', P.window, w * 0.62, h * 0.38, 0.012, -0.06, h * 0.27, front);
    L('door', P.door, 0.12, h * 0.48, 0.012, w * 0.32, h * 0.24, front);
    L('sign', aw, w * 0.6, 0.1, 0.03, 0, h + 0.09, w / 2 - 0.02);
    L('plant', P.plant, 0.14, 0.08, 0.12, -0.2, h + 0.08, -0.2);
  } else {
    L('slab', rc, 0.92, 0.1, 0.92, 0, 0.05, 0);
    L(wall, wc, w, 0.48, w, 0, 0.34, 0);
    L('dome', P.dome, 0.46, 0.46, 0.46, 0, s.h, 0);
    for (const cx of [-0.24, -0.08, 0.08, 0.24]) L('column', wc, 0.05, 0.42, 0.05, cx, 0.31, 0.38);
    L('slab', wc, w, 0.05, 0.08, 0, 0.545, 0.38);
    L('door', P.door, 0.14, 0.24, 0.012, 0, 0.22, front);
    L('pole', P.pole, 0.015, 0.5, 0.015, 0.36, 0.35, 0.36);
    L('flag', P.flag, 0.16, 0.1, 0.01, 0.44, 0.54, 0.36);
  }
}
