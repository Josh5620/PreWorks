import { expect, test } from '@playwright/test';
import { town } from './helpers';
import { isOldTown, layoutOf } from '../src/api';
import { blankDraft, draftFromRun, problems, stepsDone, toRequest } from '../src/newrun/draft';
import { homeUpsetOf, peakOf, upsetStep, worstHome } from '../src/lib/upset';
import { latestQuote } from '../src/lib/words';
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
  expect(latestQuote(detail, 6)).toBe('b');
  expect(latestQuote(detail, 1)).toBeNull();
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

test('toRequest sends no map seed or size', () => {
  expect(Object.keys(toRequest({ ...blankDraft(2), traffic: 30 })).filter((k) => k.startsWith('map_'))).toEqual([]);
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
