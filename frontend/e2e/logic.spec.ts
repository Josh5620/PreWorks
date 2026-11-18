import { expect, test } from '@playwright/test';
import type { CityMap, Place } from '../src/api';
import { upsetStep } from '../src/lib/upset';

export const API = 'http://localhost:8000/api';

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

test('upsetStep bins upset into none and four steps', () => {
  expect([0, 0.19, 0.2, 0.39, 0.4, 0.6, 0.8, 1].map(upsetStep)).toEqual([0, 0, 1, 1, 2, 3, 4, 4]);
});

test('town() reads rows into tiles, places and entrances', () => {
  const m = town(['#B#', '###'], ['shop']);
  expect(m.tiles).toEqual([1, 2, 1, 1, 1, 1]);
  expect(m.places).toEqual([{ place_id: 0, kind: 'shop', building: 1, entrances: [0, 2, 4] }]);
});
