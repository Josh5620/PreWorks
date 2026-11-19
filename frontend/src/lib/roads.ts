// The road graph read from road tiles alone: chains between junctions, and roundabout islands.
import { TILE_ROAD, type CityMap } from '../api';

/** Road tiles in path order; a chain's end tiles are junctions, dead ends or (closed) none. */
export interface Chain {
  tiles: number[];
  closed: boolean;
}

/** A tile's road neighbours, in the fixed order E, S, W, N. */
export function roadNeighbours(map: CityMap, t: number): number[] {
  const W = map.width;
  const x = t % W;
  const road = (n: number) => n >= 0 && n < map.tiles.length && map.tiles[n] === TILE_ROAD;
  return [x < W - 1 ? t + 1 : -1, t + W, x > 0 ? t - 1 : -1, t - W].filter(road);
}

/** The road graph split at every tile whose road degree is not 2; left-over loops are closed chains. */
export function roadChains(map: CityMap): Chain[] {
  const N = map.tiles.length;
  const nb = map.tiles.map((t, i) => (t === TILE_ROAD ? roadNeighbours(map, i) : []));
  const used = new Set<number>();
  const edge = (a: number, b: number) => Math.min(a, b) * N + Math.max(a, b);
  const chains: Chain[] = [];
  const walk = (start: number, next: number): number[] => {
    const tiles = [start];
    let prev = start;
    let cur = next;
    used.add(edge(prev, cur));
    while (cur !== start && nb[cur].length === 2) {
      tiles.push(cur);
      const step = nb[cur][0] === prev ? nb[cur][1] : nb[cur][0];
      prev = cur;
      cur = step;
      used.add(edge(prev, cur));
    }
    tiles.push(cur);
    return tiles;
  };
  map.tiles.forEach((t, i) => {
    if (t !== TILE_ROAD || nb[i].length === 2) return;
    if (nb[i].length === 0) chains.push({ tiles: [i], closed: false });
    for (const n of nb[i]) if (!used.has(edge(i, n))) chains.push({ tiles: walk(i, n), closed: false });
  });
  map.tiles.forEach((t, i) => {
    if (t === TILE_ROAD && nb[i].length === 2 && !used.has(edge(i, nb[i][0]))) chains.push({ tiles: walk(i, nb[i][0]).slice(0, -1), closed: true });
  });
  return chains;
}

/** Islands ringed by road with no building on them, in tile units: 1 × 1 (8 road neighbours) and 2 × 2 (12 road neighbours). */
export function roundabouts(map: CityMap): { cx: number; cy: number; r: number }[] {
  const { width: W, height: H } = map;
  const road = (x: number, y: number) => x >= 0 && y >= 0 && x < W && y < H && map.tiles[y * W + x] === TILE_ROAD;
  const built = new Set(map.places.map((p) => p.building));
  // Every tile of the n × n square at (x, y) is off-road and unbuilt, and every tile of the ring around it is road.
  const island = (x: number, y: number, n: number) => {
    for (let dy = -1; dy <= n; dy++)
      for (let dx = -1; dx <= n; dx++) {
        const inside = dx >= 0 && dy >= 0 && dx < n && dy < n;
        if (road(x + dx, y + dy) === inside || (inside && built.has((y + dy) * W + x + dx))) return false;
      }
    return true;
  };
  const found: { cx: number; cy: number; r: number }[] = [];
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) {
      if (island(x, y, 1)) found.push({ cx: x + 0.5, cy: y + 0.5, r: 1 });
      else if (island(x, y, 2)) found.push({ cx: x + 1, cy: y + 1, r: 1.5 });
    }
  return found;
}
