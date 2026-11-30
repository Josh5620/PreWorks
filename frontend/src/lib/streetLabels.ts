// Which streets the 3D map names: those with a disruption tile on them, plus the street under the pointer.
import { TILE_ROAD, type CityMap } from '../api';
import { streetNear } from './names';

/** Each named street once, disruption streets first, anchored on the street's middle tile. */
export function streetsToName(map: CityMap, disruptionTiles: number[], pointerTile: number | null): { name: string; tile: number }[] {
  const streets = map.streets ?? [];
  const names = new Set(streets.filter((s) => disruptionTiles.some((t) => s.tiles.includes(t))).map((s) => s.name));
  if (pointerTile !== null && map.tiles[pointerTile] === TILE_ROAD) {
    const near = streetNear(map, pointerTile);
    if (near) names.add(near);
  }
  return [...names].map((name) => {
    const tiles = streets.find((s) => s.name === name)!.tiles;
    return { name, tile: tiles[Math.floor(tiles.length / 2)] };
  });
}
