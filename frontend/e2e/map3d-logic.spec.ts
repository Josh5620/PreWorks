import { expect, test } from '@playwright/test';
import { layoutCallouts } from '../src/lib/callouts';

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
