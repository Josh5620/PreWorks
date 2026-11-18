import { expect, test } from '@playwright/test';
import { town } from './helpers';
import { isOldTown, layoutOf } from '../src/api';
import { blankDraft, problems, stepsDone } from '../src/newrun/draft';
import { homeUpsetOf, peakOf, upsetStep } from '../src/lib/upset';

test('upsetStep bins upset into none and four steps', () => {
  expect([0, 0.19, 0.2, 0.39, 0.4, 0.6, 0.8, 1].map(upsetStep)).toEqual([0, 0, 1, 1, 2, 3, 4, 4]);
});

test('town() reads rows into tiles, places and entrances', () => {
  const m = town(['#B#', '###'], ['shop']);
  expect(m.tiles).toEqual([1, 2, 1, 1, 1, 1]);
  expect(m.places).toEqual([{ place_id: 0, kind: 'shop', building: 1, entrances: [0, 2, 4] }]);
});

test('layoutOf reads map.layout and means grid when absent', () => {
  expect(layoutOf({})).toBe('grid');
  expect(layoutOf({ map: { layout: 'town2' } })).toBe('town2');
  expect(isOldTown({})).toBe(false); // flips in Task 8
});
test('peakOf is the first highest tick', () => {
  expect(peakOf([[0, 1], [1, 5], [2, 5]])).toBe(1);
  expect(peakOf([])).toBeNull();
});
test('homeUpsetOf keeps the most upset person per home', () => {
  const a = (agent_id: number, burden: number) => ({ agent_id, burden, place_id: 10, lost: 0, travelled: false });
  expect(homeUpsetOf([a(0, 0.3), a(1, 0.7)], new Map([[0, 10], [1, 10]])).get(10)).toBe(0.7);
});

test('stepsDone ticks disruptions, who decides and town', () => {
  const d = blankDraft(2);
  expect(stepsDone(d, problems(d), false)).toEqual([false, true, true]);
  const placed = { ...d, disruptions: [{ key: 1, kind: 'roadblock' as const, severity: 0.8, start_tick: 8, duration: 40, tiles: [5], place_id: null }] };
  expect(stepsDone(placed, problems(placed), false)[0]).toBe(true);
  const ai = { ...d, who: 'ai' as const };
  expect(stepsDone(ai, problems(ai), true)[1]).toBe(false);
  const none = { ...d, agents: '0' };
  expect(stepsDone(none, problems(none), false)[2]).toBe(false);
});
