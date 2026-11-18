import { expect, test } from '@playwright/test';
import { town } from './helpers';
import { upsetStep } from '../src/lib/upset';

test('upsetStep bins upset into none and four steps', () => {
  expect([0, 0.19, 0.2, 0.39, 0.4, 0.6, 0.8, 1].map(upsetStep)).toEqual([0, 0, 1, 1, 2, 3, 4, 4]);
});

test('town() reads rows into tiles, places and entrances', () => {
  const m = town(['#B#', '###'], ['shop']);
  expect(m.tiles).toEqual([1, 2, 1, 1, 1, 1]);
  expect(m.places).toEqual([{ place_id: 0, kind: 'shop', building: 1, entrances: [0, 2, 4] }]);
});
