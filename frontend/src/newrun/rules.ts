// Where a disruption may go on the New run map, with the reason in plain words when it may not.
import { KIND_LABELS, TILE_ROAD, type CityMap, type ConfigDisruption, type DisruptionKind, type Place } from '../api';
import { placeAtTile, placesById, splitsNetwork, straightRun, xyOf } from '../lib/geometry';
import { tilesOf } from '../lib/town';
import type { DraftDisruption } from './draft';

/** Which disruption (by list position) holds each tile, leaving out one being moved. */
function occupied(list: ConfigDisruption[], places: Map<number, Place>, except: number | null): Map<number, number> {
  const out = new Map<number, number>();
  list.forEach((d, i) => {
    if (i !== except) for (const t of tilesOf(d, places)) out.set(t, i);
  });
  return out;
}

function shareText(list: ConfigDisruption[], i: number): string {
  return `Something is already here (${KIND_LABELS[list[i].kind].toLowerCase()} ${i + 1}). Two disruptions can't share a tile.`;
}

/** Why the roads would come apart with these tiles blocked too, or null.
 *  shortcut: counts every placed disruption, not only those at the same time as this one (the backend
 *  checks overlap in time), so it can refuse two closures that never meet; fine for one-town studies. */
function splitText(map: CityMap, list: ConfigDisruption[], tiles: number[], except: number | null): string | null {
  const blocked = new Set(tiles);
  list.forEach((d, i) => {
    if (i !== except && d.kind !== 'construction') for (const t of d.tiles ?? []) blocked.add(t);
  });
  return splitsNetwork(map, blocked) ? 'This would cut the roads in two, so some homes could not be reached. Leave a way through.' : null;
}

/** Why a roadblock, a closure's first tile or construction can't go on this tile, or null if it can. */
export function spotProblem(
  map: CityMap,
  kind: DisruptionKind,
  tile: number,
  list: ConfigDisruption[],
  places: Map<number, Place>,
  byTile: Map<number, Place>,
  except: number | null,
): string | null {
  const occ = occupied(list, places, except);
  if (kind === 'construction') {
    const p = byTile.get(tile);
    if (!p) return 'Construction goes on a building. Click a building, not a road.';
    if (p.kind === 'park') return "Parks can't be closed for construction. Pick another building.";
    const held = occ.get(tile);
    return held !== undefined ? shareText(list, held) : null;
  }
  if (map.tiles[tile] !== TILE_ROAD)
    return kind === 'road_closure' ? 'A road closure starts on a road. Click a white road tile.' : 'This goes on a road. Click a white road tile.';
  const held = occ.get(tile);
  if (held !== undefined) return shareText(list, held);
  return kind === 'roadblock' ? splitText(map, list, [tile], except) : null;
}

/** A closure from one road tile to another: its tiles, or why it can't be drawn. */
export function closureFrom(
  map: CityMap,
  start: number,
  end: number,
  list: ConfigDisruption[],
  places: Map<number, Place>,
  except: number | null,
): { tiles: number[] } | { why: string } {
  const [ax, ay] = xyOf(map, start);
  const [bx, by] = xyOf(map, end);
  if (ax !== bx && ay !== by) return { why: 'A road closure runs along one straight road. Click a point on the same row or column.' };
  if (start === end) return { why: 'A road closure is at least 2 tiles long. Click a second point further along the road.' };
  const tiles = straightRun(map, start, end);
  if (!tiles) return { why: 'The closure would leave the road. Keep both ends on the same road.' };
  const occ = occupied(list, places, except);
  for (const t of tiles) {
    const held = occ.get(t);
    if (held !== undefined) return { why: shareText(list, held) };
  }
  const split = splitText(map, list, tiles, except);
  return split ? { why: split } : { tiles };
}

/** The placed disruptions on the edited map: place ids are renumbered by an edit, so a construction follows its
 *  building; anything whose road or building is gone is left out and counted. */
export function carryOver(prev: CityMap, next: CityMap, list: DraftDisruption[]): { kept: DraftDisruption[]; dropped: number } {
  const was = placesById(prev);
  const now = placeAtTile(next);
  const kept: DraftDisruption[] = [];
  for (const d of list) {
    if (d.kind === 'construction') {
      const building = d.place_id === null ? undefined : was.get(d.place_id)?.building;
      const p = building === undefined ? undefined : now.get(building);
      if (p && p.kind !== 'park') kept.push({ ...d, place_id: p.place_id });
    } else if (d.tiles.every((t) => next.tiles[t] === TILE_ROAD)) kept.push(d);
  }
  return { kept, dropped: list.length - kept.length };
}
