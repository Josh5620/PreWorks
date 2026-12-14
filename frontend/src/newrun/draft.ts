// The New run form's state, a past run's settings as a draft, and the request it sends.
import {
  daysOf,
  describeRun,
  isOldTown,
  mapSeedOf,
  STREET_PLANS,
  layoutOf,
  randomMix,
  type Activation,
  type DisruptionKind,
  type DisruptionRequest,
  type MapEdit,
  type RequestDecider,
  type RunRequest,
  type RunStatusResponse,
} from '../api';

export type Who = 'rule' | 'ai';
/** A developer test decider, used instead of the choice above when set. */
export type Test = 'none' | 'scripted' | 'rule';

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
  /** Traffic-only residents; not on the form, kept so a reused run runs the same.
   *  Null until GET /api/models gives the town's default (fresh drafts and old-town runs). */
  traffic: number | null;
  days: string;
  seed: string;
  /** The street plan (map.layout). */
  layout: string;
  /** The building mix on that plan (map seed), random for each new run. */
  town: number;
  /** Hand edits to that plan, in the order they were made (the last one is what Undo removes). */
  edits: MapEdit[];
  disruptions: DraftDisruption[];
  /** Disruptions left out because the copied run was on the old town. */
  dropped: number;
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
    traffic: null,
    days: '20',
    seed: String(Math.floor(Math.random() * 1_000_000)), // new people each run unless the user types a seed
    layout: STREET_PLANS[0].id, // homes and work apart (supervisor's request, 2026-12-11)
    town: randomMix(), // and a random building mix on it
    edits: [],
    disruptions: [],
    dropped: 0,
    test: 'none',
    activation: 'gated',
    memory: true,
    distanceRule: true,
  };
}

/** A past run's settings as a new draft, ready to run again. An old-town run's disruptions sit on roads
 *  this town lacks, so they are left out (and counted), and its traffic goes back to this town's default. */
export function draftFromRun(run: RunStatusResponse, limit: number | null): Draft {
  const c = run.config;
  const d = blankDraft(limit);
  const old = isOldTown(c);
  const decider = run.decider === 'replay' ? 'none' : run.decider;
  return {
    ...d,
    name: run.name ? `Copy of ${run.name}`.slice(0, 80) : '',
    who: decider === 'live' ? 'ai' : 'rule',
    model: decider === 'live' ? (run.model ?? '') : '',
    agents: String(c.n_agents ?? 40),
    traffic: old ? d.traffic : (c.n_traffic ?? 0),
    days: String(daysOf(c.n_ticks ?? run.n_ticks)),
    seed: String(c.seed ?? 1),
    layout: old ? d.layout : layoutOf(c),
    town: old ? d.town : mapSeedOf(c),
    edits: old ? [] : (c.map?.edits ?? []).map(([tile, kind]) => ({ tile, kind })),
    dropped: old ? (c.disruptions ?? []).length : 0,
    disruptions: (old ? [] : (c.disruptions ?? [])).map((x, i) => ({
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
  if (d.traffic !== null && (!Number.isInteger(d.traffic) || d.traffic < 0 || d.traffic > 100))
    out.traffic = { what: 'Choose between 0 and 100 traffic bots.', fix: '20 is the usual number.' };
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
    !bad.agents && !bad.traffic && !bad.days && !bad.seed,
  ];
}

/** The request for a draft that has no problems. */
export function toRequest(d: Draft): RunRequest {
  if (d.traffic === null) throw new Error('The traffic default has not loaded yet.');
  const decider = deciderOf(d);
  return {
    name: d.name.trim() || null,
    seed: num(d.seed),
    map_layout: d.layout as RunRequest['map_layout'],
    map_seed: d.town,
    map_edits: d.edits,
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
