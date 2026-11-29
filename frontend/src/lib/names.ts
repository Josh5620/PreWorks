// Street and place names (town2 only; the grid town has none) and disruptions described by them.
import { KIND_LABELS, type CityMap, type ConfigDisruption } from '../api';

/** The first street listing the tile, or null. */
function streetAt(map: CityMap, tile: number): string | null {
  return map.streets?.find((s) => s.tiles.includes(tile))?.name ?? null;
}

function placeName(map: CityMap, placeId: number): string | null {
  return map.places.find((p) => p.place_id === placeId)?.name ?? null;
}

/** "Elm Road closed", "Roadblock on Elm Road", "Construction at Mill Lane School", else the plain kind. */
export function disruptionTitle(map: CityMap | null, d: Pick<ConfigDisruption, 'kind' | 'tiles' | 'place_id'>): string {
  if (map && d.kind === 'construction' && d.place_id != null) {
    const n = placeName(map, d.place_id);
    if (n) return `Construction at ${n}`;
  }
  const tiles = d.tiles ?? [];
  const street = map && tiles.length && d.kind !== 'construction' ? streetAt(map, tiles[Math.floor(tiles.length / 2)]) : null;
  if (street) return d.kind === 'road_closure' ? `${street} closed` : `Roadblock on ${street}`;
  return KIND_LABELS[d.kind];
}

/** The same title as somewhere to be near: "the Elm Road closure", "the roadblock on Elm Road", "the road closure". */
export function nearName(map: CityMap | null, d: Pick<ConfigDisruption, 'kind' | 'tiles' | 'place_id'>): string {
  const t = disruptionTitle(map, d);
  return t.endsWith(' closed') ? `the ${t.slice(0, -7)} closure` : `the ${t[0].toLowerCase()}${t.slice(1)}`;
}

export interface Stretch {
  /** Tile index of the first tile, tiles along it, and whether it runs across (horizontal). */
  x: number;
  y: number;
  n: number;
  across: boolean;
}

/** Each street's straight stretches of 4+ tiles, horizontal first, longest first. */
export function stretchesOf(map: CityMap, tiles: number[]): Stretch[] {
  const W = map.width;
  const set = new Set(tiles);
  const out: Stretch[] = [];
  for (const across of [true, false]) {
    const step = across ? 1 : W;
    for (const t of tiles) {
      const x = t % W;
      const y = Math.floor(t / W);
      // only start at a run's first tile
      if (set.has(t - step) && (across ? x > 0 : true)) continue;
      let n = 1;
      while (set.has(t + n * step) && (!across || (x + n) % W !== 0)) n++;
      if (n >= 4) out.push({ x, y, n, across });
    }
  }
  return out.sort((a, b) => Number(b.across) - Number(a.across) || b.n - a.n);
}

/** The named street whose nearest tile is closest to a tile (by grid distance), or null (town2 only). */
export function streetNear(map: CityMap, tile: number): string | null {
  const W = map.width;
  let best: [number, string] | null = null;
  for (const s of map.streets ?? [])
    for (const t of s.tiles) {
      const d = Math.abs((t % W) - (tile % W)) + Math.abs(Math.floor(t / W) - Math.floor(tile / W));
      if (!best || d < best[0]) best = [d, s.name];
    }
  return best?.[1] ?? null;
}
