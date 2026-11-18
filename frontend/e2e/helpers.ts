import type { CityMap, Place } from '../src/api';

export const API = `http://localhost:${process.env.E2E_API_PORT ?? '8000'}/api`;

/** '#' road, 'B' building (a home unless kinds says otherwise), '.' empty. Place ids follow reading order;
 *  each place's entrances are its 4-neighbour road tiles; block is 0. */
export function town(rows: string[], kinds: Place['kind'][] = []): CityMap {
  const width = rows[0].length;
  const height = rows.length;
  const tiles = rows.join('').split('').map((c) => (c === '#' ? 1 : c === 'B' ? 2 : 0));
  const places: Place[] = [];
  tiles.forEach((t, building) => {
    if (t !== 2) return;
    const x = building % width;
    const entrances = [building - width, x > 0 ? building - 1 : -1, x < width - 1 ? building + 1 : -1, building + width].filter(
      (n) => n >= 0 && n < tiles.length && tiles[n] === 1,
    );
    places.push({ place_id: places.length, kind: kinds[places.length] ?? 'home', building, entrances });
  });
  return { width, height, block: 0, tiles, places };
}
