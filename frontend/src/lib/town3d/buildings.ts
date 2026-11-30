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
    s.roof = 0.14; // roof slab and plant box
  } else if (kind === 'shop') {
    s.w = 0.8;
    s.h = 0.3 + rnd(tile, 2) * 0.08;
    s.roof = 0.04;
  } else if (kind === 'civic') {
    s.w = 0.66;
    s.h = 0.58; // plinth 0.1 + walls 0.48
    s.roof = 0.23; // dome
  } else {
    s.w = 0.96;
    s.h = 0.04;
    const n = 2 + Math.floor(rnd(tile, 8) * 2);
    for (let k = 0; k < n; k++) s.trees.push([(rnd(tile, 10 + k) - 0.5) * 0.6, (rnd(tile, 20 + k) - 0.5) * 0.6, 1 + rnd(tile, 30 + k) * 0.5]);
  }
  return s;
}

/** Height of a tree of this scale: crown centre 0.26s plus its half-height 0.2s. */
export const treeTop = (scale: number) => 0.46 * scale;

/** The top of a building (a park's tallest tree). */
export function topOfShape(s: Shape): number {
  return s.kind === 'park' ? Math.max(s.h, ...s.trees.map((t) => treeTop(t[2]))) : s.h + s.roof;
}

export type Geo = 'box' | 'roof' | 'dome' | 'crown' | 'trunk';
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
  pad: { geo: 'box', cast: false, pick: true },
  trunk: { geo: 'trunk', cast: true, pick: true },
  crown: { geo: 'crown', cast: true, pick: true },
  road: { geo: 'box', cast: false, pick: false },
  dash: { geo: 'box', cast: false, pick: false },
} satisfies Record<string, { geo: Geo; cast: boolean; pick: boolean }>;
export type Part = keyof typeof PARTS;

/** Receives one part: colour, scale, offset from the tile centre, turn about y. */
export type Emit = (part: Part, c: number, sx: number, sy: number, sz: number, ox: number, oy: number, oz: number, rotY?: number) => void;

export function treeParts(b: Emit, x: number, z: number, s: number, seed: number): void {
  b('trunk', P.trunk, 0.05 * s, 0.14 * s, 0.05 * s, x, 0.07 * s, z);
  b('crown', P.tree, 0.36 * s, 0.4 * s, 0.36 * s, x, 0.26 * s, z, rnd(seed, 9) * 6);
}

/** Every part of one building (or park), as offsets from its tile centre. */
export function buildingParts(s: Shape, tile: number, b: Emit): void {
  if (s.kind === 'park') {
    b('pad', P.park, 0.96, 0.04, 0.96, 0, 0.02, 0);
    s.trees.forEach(([tx, tz, sc], n) => treeParts(b, tx, tz, sc, tile + n));
    return;
  }
  const { w, h, kind } = s;
  const wall: Part = `wall-${kind}`;
  const wc = P.wall[kind];
  const rc = P.roof[kind];
  b('lot', P.lot, 0.98, 0.024, 0.98, 0, 0.012, 0);
  if (kind === 'home') {
    b(wall, wc, w, h, w, 0, h / 2, 0);
    b('hip', rc, w * 1.08, s.roof, w * 1.08, 0, h + s.roof / 2, 0);
  } else if (kind === 'work') {
    b(wall, wc, w, h, w, 0, h / 2, 0);
    for (let f = 0; f < s.floors; f++) b('band', P.band, w + 0.012, FLOOR_H * 0.12, w + 0.012, 0, f * FLOOR_H + FLOOR_H * 0.55, 0);
    b('slab', rc, w + 0.03, 0.04, w + 0.03, 0, h + 0.02, 0);
    b('slab', rc, 0.2, 0.1, 0.16, 0.1, h + 0.09, -0.08);
  } else if (kind === 'shop') {
    const [fx, fz] = s.face;
    b(wall, wc, w, h, w, 0, h / 2, 0);
    b('slab', rc, w + 0.04, 0.04, w + 0.04, 0, h + 0.02, 0);
    b('awning', P.awning, fx ? 0.16 : w * 0.9, 0.025, fz ? 0.16 : w * 0.9, fx * (w / 2 + 0.08), h * 0.62, fz * (w / 2 + 0.08));
  } else {
    b('slab', rc, 0.92, 0.1, 0.92, 0, 0.05, 0);
    b(wall, wc, w, 0.48, w, 0, 0.34, 0);
    b('dome', P.dome, 0.46, 0.46, 0.46, 0, s.h, 0);
  }
}
