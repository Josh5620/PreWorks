// Per-tile brush rules for the map builder, mirroring edit_map in src/sandbox/domain/citymap.py.
// Only a preview aid: the backend stays the judge of whether the whole town is valid.
import { TILE_ROAD, type CityMap, type MapEdit } from '../api';
import { placeAtTile, xyOf } from '../lib/geometry';

export type BuildKind = MapEdit['kind'];

/** Why painting `kind` on `tile` would be refused, judged as if the stroke so far were already applied; null if allowed. Mirrors only the backend's per-tile rules. */
export function brushProblem(map: CityMap, kind: BuildKind, tile: number, stroke: ReadonlyMap<number, BuildKind>): string | null {
  const places = placeAtTile(map);
  const kindAt = (i: number): BuildKind => stroke.get(i) ?? (map.tiles[i] === TILE_ROAD ? 'road' : (places.get(i)?.kind ?? 'empty'));
  if (kindAt(tile) === kind) return kind === 'empty' ? 'It is already empty.' : `It is already a ${kind}.`;
  if (kind === 'empty') return null;
  const [x, y] = xyOf(map, tile);
  const nextToRoad = [[x, y - 1], [x - 1, y], [x + 1, y], [x, y + 1]].some(
    ([nx, ny]) => nx >= 0 && ny >= 0 && nx < map.width && ny < map.height && kindAt(ny * map.width + nx) === 'road',
  );
  if (nextToRoad) return null;
  return kind === 'road' ? 'A new road must touch a road.' : 'A building needs a road next to it.';
}

/** The edit list after a stroke: an earlier edit for the same tile is replaced (dropped from its old place), new tiles append in stroke order. */
export function mergeStroke(edits: MapEdit[], stroke: MapEdit[]): MapEdit[] {
  const painted = new Set(stroke.map((e) => e.tile));
  return [...edits.filter((e) => !painted.has(e.tile)), ...stroke];
}
