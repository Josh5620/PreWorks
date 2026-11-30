// Which streets the 3D map names: those with a disruption tile on them, plus the street under the pointer.
import type { CityMap } from '../api';

/** Each named street once, disruption streets first, anchored on the street's middle tile.
 *  A road painted by hand belongs to no street, so pointing at it names nothing. */
export function streetsToName(map: CityMap, disruptionTiles: number[], pointerTile: number | null): { name: string; tile: number }[] {
  const streets = map.streets ?? [];
  const names = new Set(streets.filter((s) => disruptionTiles.some((t) => s.tiles.includes(t))).map((s) => s.name));
  const under = pointerTile === null ? undefined : streets.find((s) => s.tiles.includes(pointerTile));
  if (under) names.add(under.name);
  return [...names].map((name) => {
    const tiles = streets.find((s) => s.name === name)!.tiles;
    return { name, tile: tiles[Math.floor(tiles.length / 2)] };
  });
}
