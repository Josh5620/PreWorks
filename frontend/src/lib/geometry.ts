// Positions on the town's tile grid: roads, places, straight runs and whether the roads stay connected.
import { TILE_ROAD, type CityMap, type ConfigDisruption, type Place } from '../api';

export function xyOf(map: CityMap, tile: number): [number, number] {
  return [tile % map.width, Math.floor(tile / map.width)];
}

function tileOf(map: CityMap, x: number, y: number): number {
  return y * map.width + x;
}

function isRoad(map: CityMap, x: number, y: number): boolean {
  return x >= 0 && y >= 0 && x < map.width && y < map.height && map.tiles[tileOf(map, x, y)] === TILE_ROAD;
}

export function manhattan(a: [number, number], b: [number, number]): number {
  return Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]);
}

export function placesById(map: CityMap): Map<number, Place> {
  return new Map(map.places.map((p) => [p.place_id, p]));
}

export function placeAtTile(map: CityMap): Map<number, Place> {
  return new Map(map.places.map((p) => [p.building, p]));
}

/** Road tiles of the straight run from one road tile to another, or null if it is not one road. */
export function straightRun(map: CityMap, a: number, b: number): number[] | null {
  const [ax, ay] = xyOf(map, a);
  const [bx, by] = xyOf(map, b);
  if (ax !== bx && ay !== by) return null;
  const dx = Math.sign(bx - ax);
  const dy = Math.sign(by - ay);
  const out: number[] = [];
  let x = ax;
  let y = ay;
  for (;;) {
    if (!isRoad(map, x, y)) return null;
    out.push(tileOf(map, x, y));
    if (x === bx && y === by) break;
    x += dx;
    y += dy;
  }
  return out;
}

/** Construction's slowed roads: road tiles within 1 + round(4 x strength) of the building
 *  (mirrors src/sandbox/domain/disruptions.py). */
function slowTiles(map: CityMap, building: number, severity: number): number[] {
  const r = 1 + Math.round(severity * 4);
  const [bx, by] = xyOf(map, building);
  const out: number[] = [];
  for (let y = by - r; y <= by + r; y++) {
    for (let x = bx - r; x <= bx + r; x++) {
      if (isRoad(map, x, y) && Math.abs(x - bx) + Math.abs(y - by) <= r) out.push(tileOf(map, x, y));
    }
  }
  return out;
}

/** Whether these blocked road tiles would split the roads in two. */
export function splitsNetwork(map: CityMap, blocked: Set<number>): boolean {
  let start = -1;
  let total = 0;
  for (let t = 0; t < map.tiles.length; t++) {
    if (map.tiles[t] === TILE_ROAD && !blocked.has(t)) {
      total++;
      if (start < 0) start = t;
    }
  }
  if (start < 0) return true;
  const seen = new Set([start]);
  const stack = [start];
  while (stack.length) {
    const t = stack.pop()!;
    const [x, y] = xyOf(map, t);
    for (const [nx, ny] of [
      [x + 1, y],
      [x - 1, y],
      [x, y + 1],
      [x, y - 1],
    ]) {
      if (!isRoad(map, nx, ny)) continue;
      const n = tileOf(map, nx, ny);
      if (!blocked.has(n) && !seen.has(n)) {
        seen.add(n);
        stack.push(n);
      }
    }
  }
  return seen.size !== total;
}

/** Where a disruption sits on the map (its middle tile), for distances and labels. */
export function disruptionAt(map: CityMap, d: ConfigDisruption): [number, number] | null {
  if (d.kind === 'construction') {
    const p = map.places.find((pl) => pl.place_id === d.place_id);
    return p ? xyOf(map, p.building) : null;
  }
  const tiles = d.tiles ?? [];
  return tiles.length ? xyOf(map, tiles[Math.floor(tiles.length / 2)]) : null;
}

export function isActive(d: { start_tick: number; duration: number }, tick: number): boolean {
  return tick >= d.start_tick && tick < d.start_tick + d.duration;
}

/** Where a disruption's sign stands: construction's building, a roadblock's tile, a closure's two ends. */
export function signTiles(d: ConfigDisruption, places: Map<number, Place>): number[] {
  if (d.kind === 'construction') {
    const p = d.place_id != null ? places.get(d.place_id) : undefined;
    return p ? [p.building] : [];
  }
  const t = d.tiles ?? [];
  return d.kind === 'roadblock' ? t.slice(0, 1) : t.length > 1 ? [t[0], t[t.length - 1]] : t;
}

/** The ground a disruption covers: construction's slowed roads and site, a closure's road. */
export function areaTiles(map: CityMap, d: ConfigDisruption, places: Map<number, Place>): number[] {
  if (d.kind === 'road_closure') return d.tiles ?? [];
  const p = d.kind === 'construction' && d.place_id != null ? places.get(d.place_id) : undefined;
  return p ? [...slowTiles(map, p.building, d.severity), p.building] : [];
}

/** The tiles a disruption takes up: its road tiles, or construction's building. */
export function tilesOf(d: ConfigDisruption, places: Map<number, Place>): number[] {
  if (d.kind === 'construction') {
    const p = d.place_id != null ? places.get(d.place_id) : undefined;
    return p ? [p.building] : [];
  }
  return d.tiles ?? [];
}
