// Typed client for the sandbox API. Vite proxies /api to the backend on port 8000.
import type {
  AgentState,
  DecisionEntry,
  DisruptionRequest,
  FramePositions,
  IndexSeries,
  MapPlace,
  MapView,
  ModelList,
  RunAccepted,
  RunInfo,
  RunRequest as GeneratedRunRequest,
  RunStats,
} from './generated/types';

export type { AgentState, DecisionEntry, DisruptionRequest, IndexSeries, ModelList, RunStats };

export interface Health {
  status: string;
  version: string;
  sim_model: string | null;
  openrouter_key_set: boolean;
  gemini_key_set: boolean;
}

export type DisruptionKind = DisruptionRequest['kind'];
export type RunStatus = RunInfo['status'];
export type Decider = RunInfo['decider'];
export type RequestDecider = NonNullable<GeneratedRunRequest['decider']>;
export type Activation = NonNullable<GeneratedRunRequest['activation']>;
export type CityMap = MapView;
export type Place = MapPlace;
export type Frame = FramePositions;
/** A position: a road tile `>= 0`, or `-1 - place_id` inside a place. */
export type Position = number;

/** The request body. Every field is sent, though the backend has defaults for each. */
export type RunRequest = Required<Omit<GeneratedRunRequest, 'disruptions'>> & {
  disruptions: DisruptionRequest[];
};

/** Tile codes in `CityMap.tiles`. */
export const TILE_EMPTY = 0;
export const TILE_ROAD = 1;
export const TILE_BUILDING = 2;

/** Zone codes: 0 inner city, 1 established suburbs, 2 outer suburbs. */
export const ZONE_NAMES = ['Inner city', 'Established suburbs', 'Outer suburbs'] as const;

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
  n_ticks?: number;
  map_seed?: number;
  map?: { seed?: number; width?: number; height?: number };
  distance_rule?: boolean;
  disruptions?: ConfigDisruption[];
  [key: string]: unknown;
}

/** `RunInfo` with its config narrowed to the fields above. */
export type RunStatusResponse = Omit<RunInfo, 'config'> & { config: RunConfig };
export type RunListItem = RunStatusResponse;

/** An HTTP error carrying the backend's `detail`, formatted for display. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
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
  return response.json() as Promise<T>;
}

export function fetchHealth(): Promise<Health> {
  return request<Health>('/api/health');
}

export function fetchMap(seed: number): Promise<CityMap> {
  return request<CityMap>(`/api/map?seed=${encodeURIComponent(seed)}`);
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

export function fetchIndex(runId: string): Promise<IndexSeries> {
  return request<IndexSeries>(`/api/runs/${encodeURIComponent(runId)}/index`);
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

export function fetchModels(): Promise<ModelList> {
  return request<ModelList>('/api/models');
}

/** How each decider is named in the UI. */
export const DECIDER_LABELS: Record<Decider, string> = {
  none: 'Distance rule (no AI)',
  rule: 'Rule-based pipeline',
  scripted: 'Scripted (offline test)',
  live: 'AI model',
  replay: 'Replay',
};

/** A short label for a run's decider: the model for a live run. */
export function deciderLabel(run: { decider: Decider; model: string | null }): string {
  return run.decider === 'live' && run.model ? run.model : DECIDER_LABELS[run.decider];
}

// ---- Time helpers -------------------------------------------------------------------

export const TICKS_PER_DAY = 4;
export const PHASES = ['Morning', 'Midday', 'Evening', 'Night'] as const;

export function isNight(tick: number): boolean {
  return tick % TICKS_PER_DAY === TICKS_PER_DAY - 1;
}

export function dayOf(tick: number): number {
  return Math.floor(tick / TICKS_PER_DAY) + 1;
}

export function phaseOf(tick: number): string {
  return PHASES[tick % TICKS_PER_DAY];
}

/** The map seed a run used, wherever the config keeps it. */
export function mapSeedOf(config: RunConfig): number {
  return config.map?.seed ?? config.map_seed ?? 1;
}
