// Shape numbers per tile, hashed from the tile number so the same town always looks the same.
import { TILE_ROAD, type CityMap, type Place } from '../../api';
import { placeAtTile, xyOf } from '../geometry';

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
  const kind = at.get(tile)?.kind ?? 'home';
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
