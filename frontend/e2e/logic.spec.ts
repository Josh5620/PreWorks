import { expect, test } from '@playwright/test';
import { API, town } from './helpers';
import { isOldTown, layoutOf, STREET_PLANS, TILE_ROAD, type CityMap } from '../src/api';
import { disruptionTitle, nearName, stretchesOf } from '../src/lib/names';
import { roadChains, roundabouts } from '../src/lib/roads';
import { lotsOf, terraceRuns, variantOf } from '../src/lib/lots';
import { blankDraft, draftFromRun, problems, stepsDone, toRequest } from '../src/newrun/draft';
import { heatStep, heatTick, homeUpsetOf, peakOf, streetHeat, upsetStep, worstHome } from '../src/lib/upset';
import { latestQuote } from '../src/lib/words';
import { niceMax } from '../src/lib/chart';
import type { AgentState, ConfigDisruption, DecisionEntry, ResidentDetail, RunConfig, RunStatusResponse } from '../src/api';

/** Residents 0, 1, 2 … with these burdens. */
const agents = (burdens: number[]): AgentState[] =>
  burdens.map((burden, agent_id) => ({ agent_id, burden, place_id: 0, lost: 0, travelled: false }));

const decision = (over: Partial<DecisionEntry>): DecisionEntry => ({
  agent_id: 0,
  call_kind: 'decide',
  trigger_kind: 'onset',
  origin_tick: 0,
  action: 'talk_to',
  target: 'A1',
  utterance: null,
  rationale: null,
  upset_raw: 0.5,
  upset_applied: null,
  charged: null,
  burden_channel: false,
  attempt: 1,
  attempts: 1,
  outcome: 'applied',
  failure_reason: null,
  earlier_failures: [],
  injected: false,
  ...over,
});

/** Decisions at ticks 2 (utterance "a"), 5 (reflection "b"), 9 (utterance "c"). */
const detail: ResidentDetail = {
  agent_id: 0,
  traits: [],
  burden: [],
  memories: [],
  decisions: [
    { tick: 2, decision: decision({ utterance: 'a' }) },
    { tick: 5, decision: decision({ call_kind: 'reflect', trigger_kind: null, origin_tick: null, action: null, target: null, rationale: 'b' }) },
    { tick: 9, decision: decision({ utterance: 'c' }) },
  ],
};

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
  expect(isOldTown({})).toBe(true);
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

test('worstHome prefers homes where two or more live, by their average upset', () => {
  // home 10: residents 0 (0.6) and 1 (0.8); home 11: resident 2 (0.9)
  expect(worstHome(agents([0.6, 0.8, 0.9]), new Map([[0, 10], [1, 10], [2, 11]]))).toBe(10);
  expect(worstHome(agents([0.01, 0.01, 0.01]), new Map([[0, 10], [1, 10], [2, 11]]))).toBeNull();
});
test('latestQuote is the newest words at or before now', () => {
  // decisions at ticks 2 (utterance "a"), 5 (reflection "b"), 9 (utterance "c")
  expect(latestQuote(detail, 6)).toEqual({ text: 'b', tick: 5 });
  expect(latestQuote(detail, 1)).toBeNull();
  // a choice with no utterance still has the resident's own reason, which the panel shows too
  const why = { ...detail, decisions: [{ tick: 3, decision: decision({ utterance: null, rationale: 'I will avoid the shop' }) }] };
  expect(latestQuote(why, 4)).toEqual({ text: 'I will avoid the shop', tick: 3 });
});

/** A finished distance-rule run with this config. */
const runWith = (config: RunConfig): RunStatusResponse => ({
  run_id: 'r',
  name: null,
  status: 'complete',
  ticks_done: 8,
  n_ticks: 8,
  failure_reason: null,
  created_at: null,
  config,
  decider: 'none',
  model: null,
  invalid: false,
});
const rb: ConfigDisruption = { kind: 'roadblock', severity: 0.8, start_tick: 1, duration: 4, tiles: [5] };
const cl: ConfigDisruption = { kind: 'road_closure', severity: 0.8, start_tick: 1, duration: 4, tiles: [5, 6] };

// the street plan and its building mix are sent; the size is fixed, so it never is
test('toRequest sends the street plan and building mix, and no size', () => {
  const d = blankDraft(2);
  const body = toRequest({ ...d, traffic: 30 });
  expect(Object.keys(body).filter((k) => k.startsWith('map_')).sort()).toEqual(['map_edits', 'map_layout', 'map_seed']);
  expect(STREET_PLANS.map((p) => p.id)).toContain(body.map_layout);
  expect(body.map_seed).toBeGreaterThanOrEqual(1);
});
test('reusing a run keeps its street plan and building mix; an old-town run gets a fresh one', () => {
  const kept = draftFromRun(runWith({ map: { layout: 'innerloop', seed: 4242 } }), 2);
  expect([kept.layout, kept.town]).toEqual(['innerloop', 4242]);
  const old = draftFromRun(runWith({ map: { seed: 1, width: 31, height: 21 } }), 2);
  expect(STREET_PLANS.map((p) => p.id)).toContain(old.layout);
});
test('reusing an old-town run drops its disruptions and says how many', () => {
  const old = draftFromRun(runWith({ map: { seed: 1, width: 31, height: 21 }, disruptions: [rb, cl] }), 2);
  expect(old.disruptions).toEqual([]);
  expect(old.dropped).toBe(2);
  const current = draftFromRun(runWith({ map: { layout: 'town2' }, disruptions: [rb, cl] }), 2);
  expect(current.disruptions).toHaveLength(2);
  expect(current.dropped).toBe(0);
});
test('reusing an old-town run takes the default traffic again; a new-town run keeps its own', () => {
  expect(draftFromRun(runWith({ map: { seed: 1, width: 31, height: 21 }, n_traffic: 60 }), 2).traffic).toBeNull();
  expect(draftFromRun(runWith({ map: { layout: 'town2' }, n_traffic: 60 }), 2).traffic).toBe(60);
});

test('roadChains splits a crossing into four arms', () => {
  const chains = roadChains(town(['..#..', '..#..', '#####', '..#..', '..#..']));
  expect(chains).toHaveLength(4);
  expect(chains.every((c) => c.tiles.length === 3 && c.tiles.includes(12) && !c.closed)).toBe(true);
});
test('roadChains keeps a staircase as one chain in path order', () => {
  const [c] = roadChains(town(['##...', '.##..', '..##.', '...##']));
  expect(c.tiles).toHaveLength(8);
  c.tiles.slice(1).forEach((t, i) => expect(Math.abs(t - c.tiles[i]) === 1 || Math.abs(t - c.tiles[i]) === 5).toBe(true));
});
test('roadChains keeps a ring of plain road as one closed chain', () => {
  const chains = roadChains(town(['.....', '.###.', '.#.#.', '.###.', '.....']));
  expect(chains).toEqual([{ tiles: [6, 7, 8, 13, 18, 17, 16, 11], closed: true }]);
});
test('roundabouts finds one- and two-tile islands', () => {
  expect(roundabouts(town(['.....', '.###.', '.#.#.', '.###.', '.....']))).toEqual([{ cx: 2.5, cy: 2.5, r: 1 }]);
  expect(roundabouts(town(['......', '.####.', '.#..#.', '.#..#.', '.####.', '......']))).toEqual([{ cx: 3, cy: 3, r: 1.5 }]);
});
test('roundabouts skips an island that holds a building', () => {
  expect(roundabouts(town(['.....', '.###.', '.#B#.', '.###.', '.....']))).toEqual([]);
  expect(roundabouts(town(['......', '.####.', '.#.B#.', '.#..#.', '.####.', '......']))).toEqual([]);
});
test('lotsOf gives every empty tile to the nearest place, the lower id on a tie', () => {
  const m = town(['#####', '#B..#', '#...#', '#..B#', '#####']);
  const lots = lotsOf(m);
  expect([lots[7], lots[17], lots[12], lots[0]]).toEqual([0, 1, 0, -1]);
});
test('variantOf is stable and uses every variant', () => {
  expect(variantOf(7, 3)).toBe(variantOf(7, 3));
  expect(new Set(Array.from({ length: 50 }, (_, i) => variantOf(i, 3))).size).toBe(3);
});
test('terraceRuns finds three homes side by side and ignores pairs', () => {
  expect(terraceRuns(town(['#####', '#BBB#', '#####']))).toEqual([[0, 1, 2]]);
  expect(terraceRuns(town(['####', '#BB#', '####']))).toEqual([]);
});
test('the grid town is drawn from its road tiles alone', async ({ request }) => {
  const grid: CityMap = await (await request.get(`${API}/map?layout=grid&seed=1&width=31&height=21&block=10`)).json();
  const covered = new Set(roadChains(grid).flatMap((c) => c.tiles));
  expect(grid.tiles.every((t, i) => t !== TILE_ROAD || covered.has(i))).toBe(true);
  expect(roundabouts(grid)).toEqual([]);
});

test('streetHeat counts residents who stay on the same road tile', () => {
  const frame = { tick: 1, steps: [[5, 7, -3], [5, 8, -3], [6, 8, -3]] };
  expect([...streetHeat(frame, 1)]).toEqual([[5, 1]]);
  expect([...streetHeat(frame, 2)].sort()).toEqual([[5, 1], [8, 1]]);
  expect(streetHeat(null, 40).size).toBe(0);
});
test('heatStep bins steps lost', () => {
  expect([0, 1, 2, 3, 5, 6, 11, 12, 40].map(heatStep)).toEqual([0, 1, 1, 2, 2, 3, 3, 3, 3]);
});
test('heatTick uses the evening before a night', () => {
  expect([heatTick(3), heatTick(5), heatTick(0)]).toEqual([2, 5, 0]);
});

test('disruptionTitle names the street or place, and falls back to the kind', () => {
  const m = { ...town(['#####', '.B...']), streets: [{ name: 'Elm Road', tiles: [0, 1, 2, 3, 4] }] };
  m.places[0].name = 'Mill Lane School';
  expect(disruptionTitle(m, { kind: 'road_closure', severity: 1, start_tick: 0, duration: 4, tiles: [1, 2, 3] })).toBe('Elm Road closed');
  expect(disruptionTitle(m, { kind: 'construction', severity: 1, start_tick: 0, duration: 4, place_id: 0 })).toBe('Construction at Mill Lane School');
  expect(disruptionTitle(town(['###']), { kind: 'roadblock', severity: 1, start_tick: 0, duration: 4, tiles: [1] })).toBe('Roadblock');
  expect(stretchesOf(m, [0, 1, 2, 3, 4])).toEqual([{ x: 0, y: 0, n: 5, across: true }]);
});

test('a roadblock is named by its middle tile, and an unnamed place falls back to the kind', () => {
  const m = { ...town(['#####', '.B...']), streets: [{ name: 'Elm Road', tiles: [2, 3, 4] }] };
  expect(disruptionTitle(m, { kind: 'roadblock', severity: 1, start_tick: 0, duration: 4, tiles: [0, 3, 4] })).toBe('Roadblock on Elm Road');
  expect(disruptionTitle(m, { kind: 'construction', severity: 1, start_tick: 0, duration: 4, place_id: 0 })).toBe('Construction');
});

test('nearName words a disruption as somewhere to be near', () => {
  const m = { ...town(['#####', '.B...']), streets: [{ name: 'Elm Road', tiles: [0, 1, 2, 3, 4] }] };
  m.places[0].name = 'Mill Lane School';
  const d = { severity: 1, start_tick: 0, duration: 4, tiles: [1, 2, 3] };
  expect(nearName(m, { ...d, kind: 'road_closure' })).toBe('the Elm Road closure');
  expect(nearName(m, { ...d, kind: 'roadblock' })).toBe('the roadblock on Elm Road');
  expect(nearName(m, { ...d, kind: 'construction', place_id: 0 })).toBe('the construction at Mill Lane School');
  expect(nearName(town(['###']), { ...d, kind: 'road_closure' })).toBe('the road closure');
});


test('chart tops are 5 or 10, so every axis label is a short number', () => {
  // The index is out of 10; tops like 11 or 7 printed labels such as 6.6000000000000005.
  expect(niceMax(0)).toBe(5);
  expect(niceMax(4.4)).toBe(5);
  expect(niceMax(4.5)).toBe(10);
  expect(niceMax(6.3)).toBe(10);
  expect(niceMax(10)).toBe(10);
  for (const top of [0, 2.2, 4.9, 6.3, 7.1, 10]) {
    const max = niceMax(top);
    for (const v of [0, 1, 2, 3, 4, 5].map((k) => (max / 5) * k).concat([max / 2]))
      expect(String(v).length).toBeLessThanOrEqual(3);
  }
});
