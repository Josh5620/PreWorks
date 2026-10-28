import { useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  ApiError,
  DECIDER_LABELS,
  TILE_BUILDING,
  TILE_ROAD,
  ZONE_NAMES,
  createRun,
  fetchMap,
  fetchModels,
  type Activation,
  type CityMap,
  type DisruptionKind,
  type DisruptionRequest,
  type ModelList,
  type RequestDecider,
  type RunRequest,
} from '../api';
import MapCanvas, { type MapMark } from './MapCanvas';

/** A disruption being drafted. Numeric fields stay strings so inputs can be cleared while typing. */
export interface DraftDisruption {
  key: number;
  kind: DisruptionKind;
  tile: number;
  placeId: number | null;
  severity: string;
  startTick: string;
  duration: string;
}

export interface SetupDraft {
  seed: string;
  mapSeed: string;
  agents: string;
  ticks: string;
  distanceRule: boolean;
  disruptions: DraftDisruption[];
  decider: RequestDecider;
  /** The OpenRouter model id for an AI model run; blank for the backend's default. */
  model: string;
  activation: Activation;
  memory: boolean;
}

export const DEFAULT_DRAFT: SetupDraft = {
  seed: '1',
  mapSeed: '1',
  agents: '40',
  ticks: '120',
  distanceRule: true,
  disruptions: [],
  decider: 'none',
  model: '',
  activation: 'gated',
  memory: true,
};

const DECIDERS: RequestDecider[] = ['none', 'rule', 'scripted', 'live'];

const KIND_LABELS: Record<DisruptionKind, string> = {
  roadblock: 'Roadblock',
  road_closure: 'Road closure',
  construction: 'Construction',
};

interface Props {
  draft: SetupDraft;
  onChange: (draft: SetupDraft) => void;
  onStarted: (runId: string) => void;
}

function toInt(value: string, field: string): number {
  const n = Number(value);
  if (value.trim() === '' || !Number.isInteger(n)) throw new Error(`${field} must be a whole number`);
  return n;
}

function toFloat(value: string, field: string): number {
  const n = Number(value);
  if (value.trim() === '' || !Number.isFinite(n)) throw new Error(`${field} must be a number`);
  return n;
}

export default function SetupPanel({ draft, onChange, onStarted }: Props) {
  const [map, setMap] = useState<CityMap | null>(null);
  const [mapError, setMapError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [models, setModels] = useState<ModelList | null>(null);
  const [modelsError, setModelsError] = useState<string | null>(null);

  const mapSeed = Number(draft.mapSeed);
  const mapSeedValid = draft.mapSeed.trim() !== '' && Number.isInteger(mapSeed);

  useEffect(() => {
    if (!mapSeedValid) return;
    let cancelled = false;
    setMapError(null);
    fetchMap(mapSeed)
      .then((m) => !cancelled && setMap(m))
      .catch((e: Error) => !cancelled && setMapError(e.message));
    return () => {
      cancelled = true;
    };
  }, [mapSeed, mapSeedValid]);

  useEffect(() => {
    let cancelled = false;
    fetchModels()
      .then((m) => !cancelled && setModels(m))
      .catch((e: Error) => !cancelled && setModelsError(e.message));
    return () => {
      cancelled = true;
    };
  }, []);

  // Prefill the model box with the backend's default once it is known.
  useEffect(() => {
    if (models && draft.model === '') update({ model: models.default_model });
    // Only when the model list arrives; later edits (even clearing the box) are the user's.
  }, [models]);

  const live = draft.decider === 'live';
  const liveBlocked = live && models?.live_key_set !== true;

  const placeByBuilding = useMemo(() => {
    const out = new Map<number, number>();
    for (const p of map?.places ?? []) out.set(p.building, p.place_id);
    return out;
  }, [map]);

  const marks: MapMark[] = useMemo(
    () => draft.disruptions.map((d) => ({ kind: d.kind, tiles: [d.tile], active: true })),
    [draft.disruptions],
  );

  function update(patch: Partial<SetupDraft>) {
    onChange({ ...draft, ...patch });
  }

  function updateDisruption(key: number, patch: Partial<DraftDisruption>) {
    update({ disruptions: draft.disruptions.map((d) => (d.key === key ? { ...d, ...patch } : d)) });
  }

  function removeDisruption(key: number) {
    update({ disruptions: draft.disruptions.filter((d) => d.key !== key) });
  }

  function handleTileClick(tile: number) {
    if (!map) return;
    const existing = draft.disruptions.find((d) => d.tile === tile);
    if (existing) {
      removeDisruption(existing.key);
      return;
    }
    const kind = map.tiles[tile];
    if (kind !== TILE_ROAD && kind !== TILE_BUILDING) return;
    const placeId = kind === TILE_BUILDING ? (placeByBuilding.get(tile) ?? null) : null;
    if (kind === TILE_BUILDING && placeId === null) return;
    const key = Math.max(0, ...draft.disruptions.map((d) => d.key)) + 1;
    update({
      disruptions: [
        ...draft.disruptions,
        {
          key,
          kind: kind === TILE_ROAD ? 'roadblock' : 'construction',
          tile,
          placeId,
          severity: '0.8',
          startTick: '8',
          duration: '40',
        },
      ],
    });
  }

  function handleMapSeedChange(value: string) {
    // Disruptions name tiles and places of one map, so a new map clears them.
    update({ mapSeed: value, disruptions: value === draft.mapSeed ? draft.disruptions : [] });
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    let body: RunRequest;
    try {
      body = {
        seed: toInt(draft.seed, 'Seed'),
        map_seed: toInt(draft.mapSeed, 'Map seed'),
        agents: toInt(draft.agents, 'Agents'),
        ticks: toInt(draft.ticks, 'Ticks'),
        // The distance rule is the no-AI path; with a decider the decisions charge burden.
        distance_rule: draft.decider === 'none' ? draft.distanceRule : true,
        decider: draft.decider,
        model: live ? draft.model.trim() || null : null,
        // Activation and memory apply only to runs with a decider.
        activation: draft.decider === 'none' ? 'gated' : draft.activation,
        memory: draft.decider === 'none' ? true : draft.memory,
        spend_cap: null,
        disruptions: draft.disruptions.map((d, i): DisruptionRequest => {
          const label = `Disruption ${i + 1}`;
          const base = {
            kind: d.kind,
            severity: toFloat(d.severity, `${label} severity`),
            start_tick: toInt(d.startTick, `${label} start tick`),
            duration: toInt(d.duration, `${label} duration`),
          };
          return d.kind === 'construction' && d.placeId !== null
            ? { ...base, place_id: d.placeId }
            : { ...base, tiles: [d.tile] };
        }),
      };
    } catch (e) {
      setError((e as Error).message);
      return;
    }
    setSubmitting(true);
    try {
      const created = await createRun(body);
      onStarted(created.run_id);
    } catch (e) {
      const prefix = e instanceof ApiError && e.status === 422 ? 'Invalid fields: ' : '';
      setError(prefix + (e as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  function tileLabel(d: DraftDisruption): string {
    if (!map) return `tile ${d.tile}`;
    const x = d.tile % map.width;
    const y = Math.floor(d.tile / map.width);
    const zone = ZONE_NAMES[map.zones[d.tile]] ?? 'unknown zone';
    const what = d.placeId !== null ? `building ${d.placeId}` : 'road';
    return `${what} at (${x}, ${y}), ${zone.toLowerCase()}`;
  }

  return (
    <form className="setup" onSubmit={handleSubmit}>
      <section className="card setup-fields">
        <h2>Run setup</h2>
        <div className="field-grid">
          <label>
            Seed
            <input inputMode="numeric" value={draft.seed} onChange={(e) => update({ seed: e.target.value })} />
          </label>
          <label>
            Map seed
            <input inputMode="numeric" value={draft.mapSeed} onChange={(e) => handleMapSeedChange(e.target.value)} />
          </label>
          <label>
            Agents
            <input inputMode="numeric" value={draft.agents} onChange={(e) => update({ agents: e.target.value })} />
          </label>
          <label>
            Ticks
            <input inputMode="numeric" value={draft.ticks} onChange={(e) => update({ ticks: e.target.value })} />
          </label>
        </div>
        <label className="decider">
          Who decides
          <select value={draft.decider} onChange={(e) => update({ decider: e.target.value as RequestDecider })}>
            {DECIDERS.map((d) => (
              <option key={d} value={d}>
                {DECIDER_LABELS[d]}
              </option>
            ))}
          </select>
        </label>
        {live && (
          <>
            <label className="decider">
              Model
              <input
                list="model-options"
                value={draft.model}
                placeholder={models?.default_model ?? 'provider/model'}
                spellCheck={false}
                disabled={liveBlocked}
                onChange={(e) => update({ model: e.target.value })}
              />
              <datalist id="model-options">
                {models?.models.map((m) => <option key={m} value={m} />)}
              </datalist>
            </label>
            {modelsError && <p className="bad small-text">Could not check the AI settings: {modelsError}</p>}
            {models && !models.live_key_set && (
              <p className="bad small-text">
                No OpenRouter key is set, so AI model runs are off. Add OPENROUTER_API_KEY to .env and restart the
                backend.
              </p>
            )}
            {models?.live_key_set && (
              <p className="hint">
                Any OpenRouter model id works. Each run stops at the ${models.spend_cap_usd.toFixed(2)} spend cap.
              </p>
            )}
          </>
        )}
        {draft.decider === 'none' ? (
          <label className="toggle">
            <input
              type="checkbox"
              checked={draft.distanceRule}
              onChange={(e) => update({ distanceRule: e.target.checked })}
            />
            Distance rule
          </label>
        ) : (
          <details className="advanced">
            <summary>Advanced</summary>
            <label>
              Activation
              <select
                value={draft.activation}
                onChange={(e) => update({ activation: e.target.value as Activation })}
              >
                <option value="gated">Gated: only agents with a reason decide</option>
                <option value="full">Full: every agent, every tick</option>
              </select>
            </label>
            <label className="toggle">
              <input type="checkbox" checked={draft.memory} onChange={(e) => update({ memory: e.target.checked })} />
              Memory (recent events, memories and reflections in prompts)
            </label>
          </details>
        )}
        <p className="hint">Ticks run four to a day: morning, midday, evening and night.</p>
      </section>

      <section className="card setup-map">
        <h2>Map</h2>
        <p className="hint">
          Click a road to add or remove a roadblock. Click a building to add or remove construction.
        </p>
        {mapError && <p className="bad">Map not available: {mapError}</p>}
        {!mapSeedValid && <p className="bad">Map seed must be a whole number.</p>}
        {map ? (
          <>
            <MapCanvas map={map} marks={marks} onTileClick={handleTileClick} label="Town map for placing disruptions" />
            <ZoneLegend />
          </>
        ) : (
          !mapError && <p>Loading map…</p>
        )}
      </section>

      <section className="card setup-list">
        <h2>Disruptions ({draft.disruptions.length})</h2>
        {draft.disruptions.length === 0 && <p className="hint">None yet. Click the map to add one.</p>}
        <ul className="disruption-list">
          {draft.disruptions.map((d) => (
            <li key={d.key}>
              <div className="disruption-head">
                <strong>{KIND_LABELS[d.kind]}</strong>
                <span className="muted">{tileLabel(d)}</span>
                <button type="button" className="link" onClick={() => removeDisruption(d.key)}>
                  Remove
                </button>
              </div>
              <div className="field-row">
                <label>
                  Severity
                  <input
                    type="number" step="0.05" min="0" max="1"
                    value={d.severity}
                    onChange={(e) => updateDisruption(d.key, { severity: e.target.value })}
                  />
                </label>
                <label>
                  Start tick
                  <input
                    type="number" step="1" min="0"
                    value={d.startTick}
                    onChange={(e) => updateDisruption(d.key, { startTick: e.target.value })}
                  />
                </label>
                <label>
                  Duration
                  <input
                    type="number" step="1" min="1"
                    value={d.duration}
                    onChange={(e) => updateDisruption(d.key, { duration: e.target.value })}
                  />
                </label>
              </div>
            </li>
          ))}
        </ul>
        {error && (
          <p className="bad" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="primary" disabled={submitting || !map || liveBlocked}>
          {submitting ? 'Starting…' : 'Run'}
        </button>
      </section>
    </form>
  );
}

export function ZoneLegend() {
  return (
    <ul className="legend">
      <li><span className="swatch zone-inner" />Inner city</li>
      <li><span className="swatch zone-established" />Established suburbs</li>
      <li><span className="swatch zone-outer" />Outer suburbs</li>
      <li><span className="swatch mark-block" />Roadblock or closure</li>
      <li><span className="swatch mark-construction" />Construction</li>
    </ul>
  );
}
