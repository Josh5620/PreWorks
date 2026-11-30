import { expect, test } from '@playwright/test';
import { layoutCallouts } from '../src/lib/callouts';
import type { CityMap } from '../src/api';
import { brushProblem, mergeStroke } from '../src/newrun/brush';
import { shapeOf } from '../src/lib/town3d/buildings';
import { town } from './helpers';

test('callouts go to the side their anchor is on', () => {
  const out = layoutCallouts([{ id: 'a', x: 100, y: 200, w: 80, h: 30 }, { id: 'b', x: 700, y: 200, w: 80, h: 30 }], 800, 500);
  expect(out.find((o) => o.id === 'a')!.side).toBe('left');
  expect(out.find((o) => o.id === 'b')!.side).toBe('right');
  expect(out.find((o) => o.id === 'a')!.left).toBe(16);
  expect(out.find((o) => o.id === 'b')!.left).toBe(800 - 16 - 80);
});
test('callouts on one side never overlap, even when anchors coincide', () => {
  const items = Array.from({ length: 8 }, (_, i) => ({ id: String(i), x: 50, y: 240, w: 90, h: 34 }));
  const out = layoutCallouts(items, 800, 500).sort((a, b) => a.top - b.top);
  for (let i = 1; i < out.length; i++) expect(out[i].top).toBeGreaterThanOrEqual(out[i - 1].top + 34 + 8);
  expect(out[0].top).toBeGreaterThanOrEqual(0);
});
test('callouts stay inside the height when they fit', () => {
  const items = Array.from({ length: 5 }, (_, i) => ({ id: String(i), x: 50, y: 480, w: 90, h: 34 }));
  for (const o of layoutCallouts(items, 800, 500)) expect(o.top + 34).toBeLessThanOrEqual(500);
});
test('each leader line runs from the label edge to its anchor', () => {
  const [o] = layoutCallouts([{ id: 'a', x: 300, y: 120, w: 80, h: 30 }], 800, 500);
  expect(o.line[0][0]).toBe(16 + 80);
  expect(o.line.at(-1)).toEqual([300, 120]);
});
test('no callouts, no output', () => expect(layoutCallouts([], 800, 500)).toEqual([]));

test.describe('brush', () => {
  const t = (x: number, y: number) => y * 5 + x;
  const map: CityMap = {
    width: 5,
    height: 4,
    tiles: Array.from({ length: 20 }, (_, i) => (Math.floor(i / 5) === 1 ? 1 : i === t(1, 0) ? 2 : 0)),
    places: [{ place_id: 0, kind: 'home', building: t(1, 0), entrances: [t(1, 1)] }],
  };
  test('a new road must touch a road, counting the stroke so far', () => {
    expect(brushProblem(map, 'road', t(1, 2), new Map())).toBeNull();
    expect(brushProblem(map, 'road', t(1, 3), new Map())).toBe('A new road must touch a road.');
    expect(brushProblem(map, 'road', t(1, 3), new Map([[t(1, 2), 'road']]))).toBeNull();
  });
  test('a building needs a road next to it', () => {
    expect(brushProblem(map, 'shop', t(1, 3), new Map())).toBe('A building needs a road next to it.');
    expect(brushProblem(map, 'shop', t(3, 0), new Map())).toBeNull();
  });
  test('painting what is already there is refused', () => {
    expect(brushProblem(map, 'home', t(1, 0), new Map())).toBe('It is already a home.');
    expect(brushProblem(map, 'road', t(0, 1), new Map())).toBe('It is already a road.');
  });
  test('erasing is left to the backend', () => {
    expect(brushProblem(map, 'empty', t(0, 1), new Map())).toBeNull();
  });
  test('a stroke replaces earlier edits of the same tile and appends new ones', () => {
    expect(mergeStroke([{ tile: 1, kind: 'road' }, { tile: 2, kind: 'home' }], [{ tile: 1, kind: 'shop' }, { tile: 3, kind: 'road' }])).toEqual([
      { tile: 2, kind: 'home' },
      { tile: 1, kind: 'shop' },
      { tile: 3, kind: 'road' },
    ]);
  });
});

test.describe('shape', () => {
  // Row 1 is a road; buildings above it face down, the shop below faces up.
  const kinds = ['home', 'work', 'shop', 'park', 'civic', 'home', 'work', 'park', 'home', 'home', 'home', 'shop', 'work', 'park'] as const;
  const map = town(['BBBBBBBB', '########', 'BBBBBB..', '........'], [...kinds]);
  const of = (kind: string) => map.places.filter((p) => p.kind === kind).map((p) => shapeOf(map, p.building)!);
  test('the same tile always gets the same shape', () => {
    for (const p of map.places) expect(shapeOf(map, p.building)).toEqual(shapeOf(map, p.building));
  });
  test('roads and empty tiles have no shape', () => {
    expect(shapeOf(map, 8)).toBeNull();
    expect(shapeOf(map, 30)).toBeNull();
  });
  test('homes are 0.6 to 0.72 wide', () => {
    for (const s of of('home')) expect(s.w >= 0.6 && s.w <= 0.72).toBe(true);
  });
  test('workplaces have 3 to 8 floors', () => {
    for (const s of of('work')) expect(s.floors >= 3 && s.floors <= 8).toBe(true);
  });
  test('parks have 2 or 3 trees', () => {
    for (const s of of('park')) expect([2, 3]).toContain(s.trees.length);
  });
  test('a shop faces a road next to it', () => {
    for (const p of map.places.filter((q) => q.kind === 'shop')) {
      const [dx, dy] = shapeOf(map, p.building)!.face;
      expect(map.tiles[p.building + dy * map.width + dx]).toBe(1);
    }
  });
});
