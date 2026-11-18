// Who owns each tile off the roads, and which homes stand side by side: read from the tiles and places alone.
import { TILE_ROAD, type CityMap } from '../api';

/** murmur3's fmix32: a well-spread unsigned 32-bit hash of an integer. */
export function hash32(n: number): number {
  let h = n | 0;
  h = Math.imul(h ^ (h >>> 16), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  return (h ^ (h >>> 16)) >>> 0;
}

/** One of n looks for a place, the same every time. */
export function variantOf(placeId: number, n: number): number {
  return hash32(placeId) % n;
}

/** Per tile, the place whose building or ground it is: a breadth-first spread over non-road tiles from every
 *  building in place-id order, so a tie goes to the lower id; −1 for roads and tiles no building reaches. Worked out once per map. */
export function lotsOf(map: CityMap): Int32Array {
  let lots = lotsCache.get(map);
  if (!lots) lotsCache.set(map, (lots = spread(map)));
  return lots;
}
const lotsCache = new WeakMap<CityMap, Int32Array>();

function spread(map: CityMap): Int32Array {
  const { width: W, tiles } = map;
  const lots = new Int32Array(tiles.length).fill(-1);
  const queue: number[] = [];
  for (const p of [...map.places].sort((a, b) => a.place_id - b.place_id)) {
    lots[p.building] = p.place_id;
    queue.push(p.building);
  }
  for (let i = 0; i < queue.length; i++) {
    const t = queue[i];
    const x = t % W;
    for (const n of [x < W - 1 ? t + 1 : -1, t + W, x > 0 ? t - 1 : -1, t - W]) {
      if (n < 0 || n >= tiles.length || tiles[n] === TILE_ROAD || lots[n] !== -1) continue;
      lots[n] = lots[t];
      queue.push(n);
    }
  }
  return lots;
}

/** Rows of three or more homes side by side, as place ids: horizontal runs first, then vertical ones from the
 *  homes left over, so a home is in one run at most. Worked out once per map; do not change the result. */
export function terraceRuns(map: CityMap): number[][] {
  let runs = runsCache.get(map);
  if (!runs) runsCache.set(map, (runs = findRuns(map)));
  return runs;
}
const runsCache = new WeakMap<CityMap, number[][]>();

function findRuns(map: CityMap): number[][] {
  const { width: W, height: H } = map;
  const home = new Map(map.places.filter((p) => p.kind === 'home').map((p) => [p.building, p.place_id]));
  const used = new Set<number>();
  const runs: number[][] = [];
  const scan = (lines: number, len: number, at: (line: number, i: number) => number) => {
    for (let l = 0; l < lines; l++) {
      let run: number[] = [];
      for (let i = 0; i <= len; i++) {
        const t = i < len ? at(l, i) : -1;
        if (t >= 0 && home.has(t) && !used.has(t)) {
          run.push(t);
          continue;
        }
        if (run.length >= 3) {
          run.forEach((r) => used.add(r));
          runs.push(run.map((r) => home.get(r)!));
        }
        run = [];
      }
    }
  };
  scan(H, W, (y, x) => y * W + x);
  scan(W, H, (x, y) => y * W + x);
  return runs;
}
