// Typed client for the sandbox API. Vite proxies /api to the backend on port 8000.
import type {
  AgentState,
  CompareReport,
  CompareResult,
  CompareRun,
  DecisionEntry,
  DisruptionRequest,
  FramePositions,
  IndexSeries,
  IndexSummaries,
  MapEdit,
  MapPlace,
  MapView,
  ModelList,
  ResidentDecision,
  ResidentDetail,
  ResidentMemory,
  RunAccepted,
  RunInfo,
  RunRequest as GeneratedRunRequest,
  RunReport,
  RunStats,
} from './generated/types';

export type {
  AgentState,
  MapEdit,
  CompareReport,
  CompareResult,
  CompareRun,
  DecisionEntry,
  DisruptionRequest,
  IndexSeries,
  ModelList,
  ResidentDecision,
  ResidentDetail,
  ResidentMemory,
  RunReport,
  RunStats,
};

export interface Health {
  status: string;
  version: string;
  sim_model: string | null;
  openrouter_key_set: boolean;
  respondents: 'synthetic' | 'real';
}

export type DisruptionKind = DisruptionRequest['kind'];
export type RunStatus = RunInfo['status'];
export type Decider = RunInfo['decider'];
export type RequestDecider = NonNullable<GeneratedRunRequest['decider']>;
export type Activation = NonNullable<GeneratedRunRequest['activation']>;
export type CityMap = MapView;
export type Place = MapPlace;
export type Frame = FramePositions;

/** The request body. Every field is sent, though the backend has defaults for each; new runs always use the current town, so no map seed or size. */
export type RunRequest = Required<Omit<GeneratedRunRequest, 'disruptions' | 'map_seed' | 'map_width' | 'map_height' | 'map_edits'>> & {
  map_seed: number;
  map_edits: MapEdit[];
  disruptions: DisruptionRequest[];
};

/** Tile codes in `CityMap.tiles`. */
export const TILE_ROAD = 1;


/** A disruption as it comes back in a run's config (fields may be absent or null). */
export interface ConfigDisruption {
  disruption_id?: number;
  kind: DisruptionKind;
  severity: number;
  start_tick: number;
  duration: number;
  tiles?: number[] | null;
  place_id?: number | null;
}

/** The fields of the canonical config record the UI reads (generated as Record<string, unknown>). */
export interface RunConfig {
  seed?: number;
  n_agents?: number;
  n_traffic?: number;
  n_ticks?: number;
  map_seed?: number;
  map?: { seed?: number; width?: number; height?: number; block?: number; layout?: string; edits?: [number, MapEdit['kind']][] };
  distance_rule?: boolean;
  disruptions?: ConfigDisruption[];
  respondents?: { name?: string };
  decision?: {
    decider?: Decider;
    model?: string | null;
    activation?: Activation;
    memory?: boolean;
  };
  [key: string]: unknown;
}

/** `RunInfo` with its config narrowed to the fields above. */
export type RunStatusResponse = Omit<RunInfo, 'config'> & { config: RunConfig };
export type RunListItem = RunStatusResponse;

/** An HTTP error carrying the backend's `detail`, formatted for display. */
export class ApiError extends Error {
  // A plain field, not a parameter property, so the e2e specs can import this file.
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = 'ApiError';
  }
}

interface ValidationIssue {
  loc?: (string | number)[];
  msg?: string;
}

function formatDetail(detail: unknown): string | null {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    // FastAPI 422: a list of {loc, msg, type}.
    return (detail as ValidationIssue[])
      .map((d) => {
        const where = (d.loc ?? []).filter((p) => p !== 'body').join('.');
        return where ? `${where}: ${d.msg ?? 'invalid'}` : (d.msg ?? 'invalid');
      })
      .join('; ');
  }
  return null;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let message = `Backend returned ${response.status}`;
    try {
      const body: unknown = await response.json();
      if (body && typeof body === 'object' && 'detail' in body) {
        message = formatDetail((body as { detail: unknown }).detail) ?? message;
      }
    } catch {
      // Not JSON; keep the status message.
    }
    throw new ApiError(response.status, message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function fetchHealth(): Promise<Health> {
  return request<Health>('/api/health');
}

function gridUrl(seed: number, width: number, height: number, block: number): string {
  return `/api/map?seed=${encodeURIComponent(seed)}&width=${width}&height=${height}&block=${block}&layout=grid`;
}

/** The street plans new runs can use (map.layout), in the order New Run lists them. */
/** fixed: every building has a set kind, so the map seed does not mix them. */
export const STREET_PLANS: { id: string; label: string; text: string; fixed?: boolean }[] = [
  { id: 'zoned', label: 'Homes and work apart', text: 'Homes in the west, offices and shops in the east: three main roads between them, and a longer back road past the park and school.', fixed: true },
  { id: 'town2', label: 'Original town', text: 'The first town: bends, three roundabouts and a dead end.' },
  { id: 'roundabout', label: 'Central roundabout', text: 'Two main roads cross at one roundabout in the middle.' },
  { id: 'highstreet_sq', label: 'High street', text: 'One long high street bends across the town.' },
  { id: 'innerloop_sq', label: 'Inner loop', text: 'A loop road rings the centre, with spokes out to the ring road.' },
  { id: 'staggered_sq', label: 'Staggered', text: 'Offset side streets, so most junctions are T-junctions.' },
];

/** Every street plan a stored run can have, including the curved ones new runs no longer offer. */
const PLAN_LABELS: Record<string, string> = {
  ...Object.fromEntries(STREET_PLANS.map((p) => [p.id, p.label])),
  highstreet: 'Winding high street',
  innerloop: 'Inner loop',
  staggered: 'Staggered streets',
};

/** A run's town layout; runs that store none were made on the grid. */
export function layoutOf(config: RunConfig): string {
  return config.map?.layout ?? 'grid';
}

/** A run made on the old grid town, which new runs no longer use. */
export function isOldTown(config: RunConfig): boolean {
  return !(layoutOf(config) in PLAN_LABELS);
}

/** A street plan's name. */
export function planLabel(layout: string): string {
  return PLAN_LABELS[layout] ?? 'old town';
}

/** A new random building mix: the map seed that shuffles the buildings on a street plan. */
export function randomMix(): number {
  return 1 + Math.floor(Math.random() * 999_999);
}

/** The town in a run's facts: "old town, map N", or the street plan and its building mix. */
export function townFacts(config: RunConfig): string[] {
  if (isOldTown(config)) return [`old town, map ${mapSeedOf(config)}`];
  return [`${planLabel(layoutOf(config))}, buildings mix ${mapSeedOf(config)}`];
}

const maps = new Map<string, Promise<CityMap>>();

/** The town a run was made on, asked for once per town. `block` only goes to the API, to rebuild a grid. */
export function fetchMapFor(c: RunConfig): Promise<CityMap> {
  const layout = layoutOf(c);
  const url =
    layout === 'grid'
      ? gridUrl(mapSeedOf(c), c.map?.width ?? DEFAULT_MAP_WIDTH, c.map?.height ?? DEFAULT_MAP_HEIGHT, c.map?.block ?? OLD_MAP_BLOCK)
      : `/api/map?layout=${encodeURIComponent(layout)}&seed=${mapSeedOf(c)}`;
  // A run with hand edits asks for its street plan with them applied (the edits are part of its key).
  const edits = layout === 'grid' ? [] : (c.map?.edits ?? []);
  const key = edits.length ? `${url}#${JSON.stringify(edits)}` : url;
  let p = maps.get(key);
  if (!p) {
    p = edits.length
      ? request<CityMap>('/api/map/preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ layout, seed: mapSeedOf(c), edits: edits.map(([tile, kind]) => ({ tile, kind })) }),
        })
      : request<CityMap>(url);
    maps.set(key, p);
    p.catch(() => maps.delete(key));
  }
  return p;
}

export function createRun(body: RunRequest): Promise<RunAccepted> {
  return request<RunAccepted>('/api/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function listRuns(): Promise<RunListItem[]> {
  return request<RunListItem[]>('/api/runs');
}

export function fetchRun(runId: string): Promise<RunStatusResponse> {
  return request<RunStatusResponse>(`/api/runs/${encodeURIComponent(runId)}`);
}

// The simulator scores the disruption index 0 to 100; the app shows it 0 to 10, converted here as it arrives.
const tenth = (v: number) => v / 10;
const seriesTo10 = (s: IndexSeries): IndexSeries => ({ all: s.all.map(([t, v]) => [t, tenth(v)]) });
const summaryTo10 = (s: IndexSummaries): IndexSummaries => ({ all: { ...s.all, mean: tenth(s.all.mean), peak: tenth(s.all.peak), final: tenth(s.all.final) } });
const reportTo10 = (r: RunReport): RunReport => ({ ...r, mean_index: tenth(r.mean_index), hit_index: tenth(r.hit_index), everyday_index: tenth(r.everyday_index), peak_index: tenth(r.peak_index) });
const compareTo10 = (c: CompareResult): CompareResult => ({ runs: c.runs.map((r) => ({ ...r, index: seriesTo10(r.index), summary: summaryTo10(r.summary), hit_index: tenth(r.hit_index) })) });
const compareReportTo10 = (c: CompareReport): CompareReport => ({
  ...c,
  runs: c.runs.map((r) => ({ ...r, index: seriesTo10(r.index), summary: summaryTo10(r.summary), report: reportTo10(r.report) })),
});

export function fetchIndex(runId: string): Promise<IndexSeries> {
  return request<IndexSeries>(`/api/runs/${encodeURIComponent(runId)}/index`).then(seriesTo10);
}

/** A day tick's movement, or null at night (the backend answers 404 when tick % 4 == 3). */
export async function fetchFrame(runId: string, tick: number): Promise<Frame | null> {
  if (isNight(tick)) return null;
  try {
    return await request<Frame>(`/api/runs/${encodeURIComponent(runId)}/frames/${tick}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

export function fetchAgents(runId: string, tick: number): Promise<AgentState[]> {
  return request<AgentState[]>(`/api/runs/${encodeURIComponent(runId)}/agents/${tick}`);
}

/** The calls made at a tick, one per agent and call kind (empty for a run without decisions). */
export function fetchDecisions(runId: string, tick: number): Promise<DecisionEntry[]> {
  return request<DecisionEntry[]>(`/api/runs/${encodeURIComponent(runId)}/decisions/${tick}`);
}

export function fetchStats(runId: string): Promise<RunStats> {
  return request<RunStats>(`/api/runs/${encodeURIComponent(runId)}/stats`);
}

/** A finished run's report: counted facts, and the written analysis once made. */
export function fetchReport(runId: string): Promise<RunReport> {
  return request<RunReport>(`/api/runs/${encodeURIComponent(runId)}/report`).then(reportTo10);
}

/** Writes the analysis with one AI call (once; a kept one comes back with no call). */
export function writeReport(runId: string, retry = false): Promise<RunReport> {
  return request<RunReport>(`/api/runs/${encodeURIComponent(runId)}/report/analysis${retry ? '?retry=true' : ''}`, { method: 'POST' }).then(reportTo10);
}

export function fetchModels(): Promise<ModelList> {
  return request<ModelList>('/api/models');
}

export function stopRun(runId: string): Promise<RunStatusResponse> {
  return request<RunStatusResponse>(`/api/runs/${encodeURIComponent(runId)}/stop`, { method: 'POST' });
}

export function renameRun(runId: string, name: string | null): Promise<RunStatusResponse> {
  return request<RunStatusResponse>(`/api/runs/${encodeURIComponent(runId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
}

export function deleteRun(runId: string): Promise<void> {
  return request<void>(`/api/runs/${encodeURIComponent(runId)}`, { method: 'DELETE' });
}

export function fetchResident(runId: string, agentId: number): Promise<ResidentDetail> {
  return request<ResidentDetail>(`/api/runs/${encodeURIComponent(runId)}/residents/${agentId}`);
}

export function compareRuns(runIds: string[]): Promise<CompareResult> {
  const query = runIds.map((id) => `runs=${encodeURIComponent(id)}`).join('&');
  return request<CompareResult>(`/api/compare?${query}`).then(compareTo10);
}

/** 2 to 4 finished runs side by side: counted facts, and the written comparison once made. */
export function fetchCompareReport(runIds: string[]): Promise<CompareReport> {
  return request<CompareReport>(`/api/compare/report?runs=${runIds.map(encodeURIComponent).join(',')}`).then(compareReportTo10);
}

/** Write the comparison (one AI call), or return the one already kept. */
export function writeCompareReport(runIds: string[], retry = false): Promise<CompareReport> {
  return request<CompareReport>(`/api/compare/report/analysis?runs=${runIds.map(encodeURIComponent).join(',')}${retry ? '&retry=true' : ''}`, { method: 'POST' }).then(compareReportTo10);
}

/** Where the browser downloads a run's data from. */
export function exportUrl(runId: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/export`;
}

/** How each decider is named in the UI. */
export const DECIDER_LABELS: Record<Decider, string> = {
  none: 'Distance rule',
  rule: 'Fixed rule',
  scripted: 'Scripted replies',
  live: 'AI model',
  replay: 'Replay',
};

/** A short label for a run's decider. */
export const KIND_LABELS: Record<DisruptionKind, string> = {
  roadblock: 'Roadblock',
  road_closure: 'Road closure',
  construction: 'Construction',
};

export const STATUS_LABELS: Record<RunStatus, string> = {
  pending: 'Waiting',
  running: 'Running',
  complete: 'Complete',
  failed: 'Failed',
  stopped: 'Stopped',
};

/** What a run's setup comes to, for a run nobody has named. */
export function describeRun(run: { decider: Decider; config: RunConfig }): string {
  const kinds = (run.config.disruptions ?? []).map((d) => KIND_LABELS[d.kind]);
  const what = kinds.length === 0 ? 'No disruptions' : kinds.length === 1 ? kinds[0] : `${kinds.length} disruptions`;
  const who = run.decider === 'none' ? 'distance rule' : run.decider === 'live' ? 'AI model' : 'fixed rule';
  return `${what}, ${who}`; // the seed is in the run's facts line, not its name
}

/** The name people see: the one it was given, else what its setup comes to. */
export function runLabel(run: { name?: string | null; decider: Decider; config: RunConfig }): string {
  return run.name ?? describeRun(run);
}

/** Whose answers a run's residents were copied from. */
export function residentsLabel(config: RunConfig): string {
  return config.respondents?.name === 'respondents.csv'
    ? 'Residents copied from real survey responses'
    : 'Made-up test residents';
}

/** A backend message without its failure code ("placement: ..."), for reading. */
export function plainError(message: string): string {
  const text = message.replace(/^(placement|setup|auth|error|stopped):\s*/, '');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

const PLACE_KINDS: Record<Place['kind'], string> = {
  home: 'a home',
  work: 'a workplace',
  shop: 'a shop',
  civic: 'a public building',
  park: 'a park',
};

/** Plural names for the map key: "Homes", "Workplaces". */
export const PLACE_KIND_NAMES: Record<Place['kind'], string> = {
  home: 'Homes',
  work: 'Workplaces',
  shop: 'Shops',
  civic: 'Public buildings',
  park: 'Parks',
};

export function placeLabel(map: CityMap | null, placeId: number): string {
  const place = map?.places.find((p) => p.place_id === placeId);
  if (!place) return `place ${placeId}`;
  return place.name ?? PLACE_KINDS[place.kind];
}

/** Stored text with the model's ids ("A12", "P301") written out for a reader. */
export function plainRefs(text: string, map: CityMap | null): string {
  return text
    .replace(/\bA(\d+)\b/g, 'Resident $1')
    .replace(/\bP(\d+)\b/g, (_, id: string) => placeLabel(map, Number(id)));
}

// ---- Time helpers -------------------------------------------------------------------

export const TICKS_PER_DAY = 4;
export const PHASES = ['Morning', 'Midday', 'Evening', 'Night'] as const;
export const DEFAULT_MAP_WIDTH = 31;
export const DEFAULT_MAP_HEIGHT = 21;
/** Grid runs recorded before 6 Nov 2026 store no block and had a road every 5 tiles. */
export const OLD_MAP_BLOCK = 5;

export function isNight(tick: number): boolean {
  return tick % TICKS_PER_DAY === TICKS_PER_DAY - 1;
}

export function dayOf(tick: number): number {
  return Math.floor(tick / TICKS_PER_DAY) + 1;
}

/** How many days a number of ticks spans (fractional for a part day). */
export function daysOf(ticks: number): number {
  return ticks / TICKS_PER_DAY;
}

export function phaseOf(tick: number): string {
  return PHASES[tick % TICKS_PER_DAY];
}

/** "Day 3, morning". */
export function tickLabel(tick: number): string {
  return `Day ${dayOf(tick)}, ${phaseOf(tick).toLowerCase()}`;
}

/** The map seed a run used, wherever the config keeps it. */
export function mapSeedOf(config: RunConfig): number {
  return config.map?.seed ?? config.map_seed ?? 1;
}
