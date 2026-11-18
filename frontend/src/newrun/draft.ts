// The New run form's state, a past run's settings as a draft, and the request it sends.
import {
  DEFAULT_MAP_HEIGHT,
  DEFAULT_MAP_WIDTH,
  describeRun,
  mapSeedOf,
  type Activation,
  type DisruptionKind,
  type DisruptionRequest,
  type RequestDecider,
  type RunRequest,
  type RunStatusResponse,
} from '../api';

export type Who = 'rule' | 'ai';
/** A developer test decider, used instead of the choice above when set. */
export type Test = 'none' | 'scripted' | 'rule';
export type MapSize = 'small' | 'standard' | 'large';

export const MAP_SIZES: Record<MapSize, { label: string; w: number; h: number }> = {
  small: { label: 'Small', w: 21, h: 21 },
  standard: { label: 'Standard', w: DEFAULT_MAP_WIDTH, h: DEFAULT_MAP_HEIGHT },
  large: { label: 'Large', w: 41, h: 31 },
};

/** A disruption being set up, in the shape the run config stores (so the map painter draws it as is). */
export interface DraftDisruption {
  key: number;
  kind: DisruptionKind;
  severity: number;
  start_tick: number;
  duration: number;
  tiles: number[];
  place_id: number | null;
}

/** Number fields stay text so they can be cleared while typing. */
export interface Draft {
  name: string;
  who: Who;
  model: string;
  limit: string;
  agents: string;
  /** Traffic-only residents; not on the form, kept so a reused run runs the same. */
  traffic: number;
  days: string;
  seed: string;
  mapSeed: number;
  size: MapSize;
  disruptions: DraftDisruption[];
  test: Test;
  activation: Activation;
  memory: boolean;
  distanceRule: boolean;
}

export const NEW_DISRUPTION = { severity: 0.8, start_tick: 8, duration: 40 };

export function blankDraft(limit: number | null): Draft {
  return {
    name: '',
    who: 'rule',
    model: '',
    limit: limit === null ? '' : `$${limit.toFixed(2)}`,
    agents: '40',
    traffic: 30,
    days: '30',
    seed: String(Math.floor(Math.random() * 1_000_000)), // new people each run unless the user types a seed
    mapSeed: 1,
    size: 'standard',
    disruptions: [],
    test: 'none',
    activation: 'gated',
    memory: true,
    distanceRule: true,
  };
}

function sizeOf(w?: number, h?: number): MapSize {
  const hit = (Object.keys(MAP_SIZES) as MapSize[]).find((k) => MAP_SIZES[k].w === w && MAP_SIZES[k].h === h);
  return hit ?? 'standard';
}

/** A past run's settings as a new draft, ready to run again. */
export function draftFromRun(run: RunStatusResponse, limit: number | null): Draft {
  const c = run.config;
  const d = blankDraft(limit);
  const decider = run.decider === 'replay' ? 'none' : run.decider;
  return {
    ...d,
    name: run.name ? `Copy of ${run.name}`.slice(0, 80) : '',
    who: decider === 'live' ? 'ai' : 'rule',
    model: decider === 'live' ? (run.model ?? '') : '',
    agents: String(c.n_agents ?? 40),
    traffic: c.n_traffic ?? 0,
    days: String((c.n_ticks ?? run.n_ticks) / 4),
    seed: String(c.seed ?? 1),
    mapSeed: mapSeedOf(c),
    size: sizeOf(c.map?.width, c.map?.height),
    disruptions: (c.disruptions ?? []).map((x, i) => ({
      key: i + 1,
      kind: x.kind,
      severity: x.severity,
      start_tick: x.start_tick,
      duration: x.duration,
      tiles: x.tiles ?? [],
      place_id: x.place_id ?? null,
    })),
    test: decider === 'scripted' || decider === 'rule' ? decider : 'none',
    activation: c.decision?.activation ?? 'gated',
    memory: c.decision?.memory ?? true,
    distanceRule: c.distance_rule ?? true,
  };
}

/** Who actually decides: a test decider overrides the choice above. */
export function deciderOf(d: Draft): RequestDecider {
  if (d.test !== 'none') return d.test;
  return d.who === 'ai' ? 'live' : 'none';
}

export const num = (s: string): number => Number(String(s).replace(/[^0-9.\-]/g, ''));
export const ticksOf = (d: Draft): number => Math.round(num(d.days) * 4);

/** What went wrong, and how to fix it. */
export interface Problem {
  what: string;
  fix?: string;
}

/** Problems with the form, by field; empty when it can be sent. */
export function problems(d: Draft): Record<string, Problem> {
  const out: Record<string, Problem> = {};
  const agents = num(d.agents);
  if (!Number.isInteger(agents) || agents < 1 || agents > 100) out.agents = { what: 'Choose between 1 and 100 residents.', fix: '40 is the usual size.' };
  const days = num(d.days);
  if (!d.days.trim() || !(days > 0) || days > 120 || !Number.isInteger(days * 4)) out.days = { what: 'Choose between 1 and 120 days.', fix: 'Parts of a day go in quarters, like 7.25.' };
  const seed = num(d.seed);
  if (!d.seed.trim() || !Number.isInteger(seed) || seed < 0) out.seed = { what: 'Use a whole number, 0 or more.' };
  if (deciderOf(d) === 'live') {
    const limit = num(d.limit);
    if (!d.limit.trim() || !(limit > 0)) out.limit = { what: 'Set a limit above $0.', fix: 'The run stops itself when it reaches it.' };
  }
  const ticks = ticksOf(d);
  if (!out.days)
    d.disruptions.forEach((x) => {
      if (x.start_tick >= ticks) out[`dis-${x.key}`] = { what: `Starts after the run ends (day ${days}).`, fix: 'Start it earlier or make the run longer.' };
      else if (x.start_tick + x.duration > ticks)
        out[`dis-${x.key}`] = { what: `Ends after the run does (day ${days}).`, fix: 'Shorten it or make the run longer.' };
    });
  return out;
}

/** Whether steps 1 to 3 are done; step 4 is ticked by the page while the run starts. */
export function stepsDone(d: Draft, bad: Record<string, Problem>, noKey: boolean): [boolean, boolean, boolean] {
  return [
    d.disruptions.length > 0 && !Object.keys(bad).some((k) => k.startsWith('dis-')),
    !bad.limit && !(d.who === 'ai' && noKey),
    !bad.agents && !bad.days && !bad.seed,
  ];
}

/** The request for a draft that has no problems. */
export function toRequest(d: Draft): RunRequest {
  const decider = deciderOf(d);
  const size = MAP_SIZES[d.size];
  return {
    name: d.name.trim() || null,
    seed: num(d.seed),
    map_seed: d.mapSeed,
    map_width: size.w,
    map_height: size.h,
    agents: num(d.agents),
    traffic: d.traffic,
    ticks: ticksOf(d),
    // Without a decider the distance rule can be switched off for a control run; with one it must stay on.
    distance_rule: decider === 'none' ? d.distanceRule : true,
    decider,
    model: decider === 'live' ? d.model || null : null,
    // Activation and memory apply only to runs with a decider.
    activation: decider === 'none' ? 'gated' : d.activation,
    memory: decider === 'none' ? true : d.memory,
    spend_cap: decider === 'live' ? num(d.limit) : null,
    disruptions: d.disruptions.map((x): DisruptionRequest => {
      const base = { kind: x.kind, severity: x.severity, start_tick: x.start_tick, duration: x.duration };
      return x.kind === 'construction' ? { ...base, place_id: x.place_id } : { ...base, tiles: x.tiles };
    }),
  };
}

/** The name a run gets when left blank, as the placeholder shows. */
export function autoName(d: Draft): string {
  return describeRun({ decider: deciderOf(d), config: { disruptions: d.disruptions, seed: num(d.seed) } });
}
