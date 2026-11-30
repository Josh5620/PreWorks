import { expect, test, type APIRequestContext } from '@playwright/test';
import { layoutCallouts } from '../src/lib/callouts';
import type { CityMap } from '../src/api';
import { brushProblem, mergeStroke } from '../src/newrun/brush';
import { moversAt } from '../src/lib/movers';
import { shapeOf } from '../src/lib/town3d/buildings';
import { streetsToName } from '../src/lib/streetLabels';
import { heatShown, heatSoFar, scaledHeatStep } from '../src/lib/upset';
import { heatRenderOrder, WASH_ORDER } from '../src/lib/town3d/overlays';
import { API, town } from './helpers';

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
test('leaders on one side never cross, even when a tall label pushes the others down', () => {
  // Sorted by anchor height alone, a (far) sits above b (near) but both are pushed below b's anchor, so a's leader
  // runs down across b's.
  const items = [
    { id: 't', x: 50, y: 100, w: 80, h: 200 },
    { id: 'a', x: 450, y: 150, w: 80, h: 30 },
    { id: 'b', x: 150, y: 160, w: 80, h: 30 },
  ];
  const out = layoutCallouts(items, 1000, 600);
  const leg = (id: string) => out.find((o) => o.id === id)!.line.slice(1) as [number, number][];
  const turn = (p: number[], q: number[], r: number[]) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
  const cross = ([p, q]: number[][], [r, s]: number[][]) => turn(p, q, r) * turn(p, q, s) < 0 && turn(r, s, p) * turn(r, s, q) < 0;
  for (const [x, y] of [['t', 'a'], ['t', 'b'], ['a', 'b']]) expect(cross(leg(x), leg(y)), `${x} and ${y}`).toBe(false);
});
test('the side follows the town centre when one is given', () => {
  const out = layoutCallouts([{ id: 'a', x: 300, y: 200, w: 80, h: 30 }], 800, 500, 16, 8, 200);
  expect(out[0].side).toBe('right');
});
test('no callout sits above the minimum top, even with its anchor up there', () => {
  const items = Array.from({ length: 3 }, (_, i) => ({ id: String(i), x: 50, y: 10 + i, w: 90, h: 34 }));
  const out = layoutCallouts(items, 800, 500, 16, 8, 400, 120).sort((a, b) => a.top - b.top);
  expect(out[0].top).toBe(120);
  for (let i = 1; i < out.length; i++) expect(out[i].top).toBeGreaterThanOrEqual(out[i - 1].top + 34 + 8);
});
test('no callouts, no output',() => expect(layoutCallouts([], 800, 500)).toEqual([]));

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
    expect(brushProblem(map, 'empty', t(3, 3), new Map())).toBe('It is already empty.');
    expect(brushProblem(map, 'empty', t(3, 3), new Map([[t(3, 3), 'road']]))).toBeNull();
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
  test('parks have 5 trees', () => {
    for (const s of of('park')) expect(s.trees.length).toBe(5);
  });
  test('a shop faces a road next to it', () => {
    for (const p of map.places.filter((q) => q.kind === 'shop')) {
      const [dx, dy] = shapeOf(map, p.building)!.face;
      expect(map.tiles[p.building + dy * map.width + dx]).toBe(1);
    }
  });
});

test.describe('movers', () => {
  // Row 1 is a road, 6 wide; two homes above it. Tile = y * 6 + x.
  const map = town(['BB....', '######', '......']);
  const ag = (agent_id: number, place_id: number) => ({ agent_id, place_id, burden: 0, lost: 0, travelled: false });
  const agents = [ag(7, 0), ag(8, 1)];
  const at = (x: number, y: number) => y * 6 + x;
  const frame = (rows: number[][]) => ({ tick: 0, steps: Array.from({ length: 60 }, (_, k) => rows[Math.min(k, rows.length - 1)]) });
  test('going east keeps 0.2 north of the road centre line', () => {
    const { movers } = moversAt(map, frame([[at(1, 1), at(0, 0), at(3, 1)], [at(2, 1), at(0, 0), at(3, 1)]]), agents, 0);
    const m = movers.find((o) => o.id === 7)!;
    expect(m.ux).toBe(1);
    expect(m.uy).toBe(0);
    expect(m.gx).toBeCloseTo(1.5);
    expect(m.gy).toBeCloseTo(1.5 - 0.2);
  });
  test('going south keeps 0.2 east', () => {
    const { movers } = moversAt(map, frame([[at(2, 0), at(0, 0)], [at(2, 1), at(0, 0)]]), agents, 0);
    const m = movers.find((o) => o.id === 7)!;
    expect([m.ux, m.uy]).toEqual([0, 1]);
    expect(m.gx).toBeCloseTo(2.5 + 0.2);
    expect(m.gy).toBeCloseTo(0.5);
  });
  test('half a step is half way between the tiles', () => {
    const { movers } = moversAt(map, frame([[at(1, 1), at(0, 0)], [at(2, 1), at(0, 0)]]), agents, 0.5);
    expect(movers.find((o) => o.id === 7)!.gx).toBeCloseTo(2);
  });
  test('residents indoors are not drawn and are listed with their place', () => {
    const { movers, indoors } = moversAt(map, frame([[at(1, 1), -1 - 1]]), agents, 0);
    expect(movers.map((o) => o.id)).toEqual([7]);
    expect(indoors.get(8)).toBe(1);
  });
  test('columns past the agents are cars', () => {
    const { movers } = moversAt(map, frame([[at(1, 1), at(0, 0), at(3, 1)]]), agents, 0);
    expect(movers.filter((o) => o.car)).toHaveLength(1);
    expect(movers.filter((o) => !o.car).map((o) => o.id)).toEqual([7, 8]);
  });
  test('with no frame everyone is indoors at their place', () => {
    const { movers, indoors } = moversAt(map, null, agents, 3);
    expect(movers).toEqual([]);
    expect(indoors.get(7)).toBe(0);
  });
  test('standing still keeps the heading from the tile before', () => {
    const { movers } = moversAt(map, frame([[at(1, 1)], [at(2, 1)]]), [agents[0]], 1);
    const m = movers[0];
    expect([m.ux, m.uy]).toEqual([1, 0]);
    expect(m.gx).toBeCloseTo(2.5);
    expect(m.gy).toBeCloseTo(1.5 - 0.2);
  });
  test('step 59 and step 60 both sit at the step-59 tile, with no slide', () => {
    const rows = Array.from({ length: 60 }, (_, k) => [k < 59 ? at(3, 1) : at(4, 1)]);
    for (const step of [59, 60]) {
      const { movers, indoors } = moversAt(map, { tick: 0, steps: rows }, [agents[0]], step);
      expect(indoors.size).toBe(0);
      expect(movers).toHaveLength(1);
      expect([movers[0].ux, movers[0].uy]).toEqual([1, 0]);
      expect(movers[0].gx).toBeCloseTo(4.5);
      expect(movers[0].gy).toBeCloseTo(1.5 - 0.2);
    }
  });
});

test.describe('street names', () => {
  // town2's streets; tiles that belong to exactly one street
  const load = async (request: APIRequestContext) => {
    const map: CityMap = await (await request.get(`${API}/map?layout=town2&seed=1`)).json();
    const only = (s: { tiles: number[] }) => s.tiles.find((t) => map.streets!.filter((o) => o.tiles.includes(t)).length === 1)!;
    return { map, a: map.streets![0], b: map.streets![1], only };
  };
  test('no disruption and no pointer names no street', async ({ request }) => {
    const { map } = await load(request);
    expect(streetsToName(map, [], null)).toEqual([]);
  });
  test('a roadblock names exactly the street it is on, at its middle tile', async ({ request }) => {
    const { map, a, only } = await load(request);
    expect(streetsToName(map, [only(a)], null)).toEqual([{ name: a.name, tile: a.tiles[Math.floor(a.tiles.length / 2)] }]);
  });
  test('the street under the pointer is named too', async ({ request }) => {
    const { map, a, b, only } = await load(request);
    expect(streetsToName(map, [only(a)], only(b)).map((s) => s.name)).toEqual([a.name, b.name]);
  });
  test('a road painted by hand belongs to no street, so pointing at it names nothing', async ({ request }) => {
    const { map } = await load(request);
    // a road tile with empty ground beyond it, painted one tile further out
    const W = map.width;
    const from = map.tiles.findIndex((t, i) => t === 1 && i % W > 0 && map.tiles[i - 1] === 0 && map.tiles[i - 2] === 0);
    const painted = from - 1;
    const edited: CityMap = await (
      await request.post(`${API}/map/preview`, { data: { layout: 'town2', seed: 1, edits: [{ tile: painted, kind: 'road' }] } })
    ).json();
    expect(edited.tiles[painted]).toBe(1);
    expect(edited.streets!.some((s) => s.tiles.includes(painted))).toBe(false);
    expect(streetsToName(edited, [], painted)).toEqual([]);
  });
});

test.describe('heat over the run', () => {
  // two columns: 0 a resident, 1 a traffic car; a pair of steps on the same road tile is one step lost
  const a = { tick: 0, steps: [[5, 5], [5, 5]] };
  const b = { tick: 1, steps: [[5, -1], [5, -1]] };
  test('adds up everyone stuck, residents and traffic, over the quarter-days', () => {
    expect(heatSoFar([a, b])).toEqual(new Map([[5, 3]]));
  });
  test('a quarter-day not loaded adds nothing', () => {
    expect(heatSoFar([null, null])).toEqual(new Map());
  });
  test('while a quarter-day loads, the last full total made at or before the playhead stays shown', () => {
    const last = { t: 0, total: new Map([[5, 2]]) };
    expect(heatShown([a, undefined], last)).toEqual({ t: 0, total: last.total, loading: true });
  });
  test('a total from later days is never shown while scrubbed back', () => {
    const later = { t: 3, total: new Map([[5, 9]]) };
    expect(heatShown([a, undefined], later)).toEqual({ t: 1, total: null, loading: true });
  });
  test('once every quarter-day is in, the total is their sum', () => {
    expect(heatShown([a, b], null)).toEqual({ t: 1, total: new Map([[5, 3]]), loading: false });
  });
  test('heat lies under a disruption area in the normal view, over the dim wash in the heat view', () => {
    expect(heatRenderOrder({ heat: new Map() })).toBe(0);
    expect(heatRenderOrder({ heat: new Map(), heatMax: 4, dim: true })).toBe(WASH_ORDER + 1);
  });
  test('steps spread on a square-root scale of the busiest road, so a few jams do not push the rest to the lightest', () => {
    expect(scaledHeatStep(0, 9)).toBe(0);
    expect(scaledHeatStep(1, 9)).toBe(1);
    expect(scaledHeatStep(2, 9)).toBe(2);
    expect(scaledHeatStep(4, 9)).toBe(2);
    expect(scaledHeatStep(5, 9)).toBe(3);
    expect(scaledHeatStep(1, 1)).toBe(3);
  });
});
