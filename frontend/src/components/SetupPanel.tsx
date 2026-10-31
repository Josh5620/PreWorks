import { useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  ApiError,
  DECIDER_LABELS,
  DEFAULT_MAP_HEIGHT,
  DEFAULT_MAP_WIDTH,
  KIND_LABELS,
  TILE_BUILDING,
  TILE_ROAD,
  ZONE_NAMES,
  createRun,
  fetchMap,
  fetchModels,
  mapSeedOf,
  plainError,
  tickLabel,
  type Activation,
  type CityMap,
  type DisruptionKind,
  type DisruptionRequest,
  type ModelList,
  type RequestDecider,
  type RunRequest,
  type RunStatusResponse,
} from '../api';
import MapCanvas, { type MapMark } from './MapCanvas';

/** A disruption being drafted. Numeric fields stay strings so inputs can be cleared while typing. */
export interface DraftDisruption {
  key: number;
  kind: DisruptionKind;
  /** Road tiles: one for a roadblock, a straight run for a closure, none for construction. */
  tiles: number[];
  placeId: number | null;
  severity: string;
  startTick: string;
  duration: string;
}

export interface SetupDraft {
  name: string;
  seed: string;
  mapSeed: string;
  mapWidth: number;
  mapHeight: number;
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
  name: '',
  seed: '1',
  mapSeed: '1',
  mapWidth: DEFAULT_MAP_WIDTH,
  mapHeight: DEFAULT_MAP_HEIGHT,
  agents: '40',
  ticks: '120',
  distanceRule: true,
  disruptions: [],
  decider: 'none',
  model: '',
  activation: 'gated',
  memory: true,
};

/** A past run's settings as a new draft, ready to run again. */
export function draftFromRun(run: RunStatusResponse): SetupDraft {
  const c = run.config;
  const decider: RequestDecider = run.decider === 'replay' ? 'none' : run.decider;
  return {
    name: '',
    seed: String(c.seed ?? 1),
    mapSeed: String(mapSeedOf(c)),
    mapWidth: c.map?.width ?? DEFAULT_MAP_WIDTH,
    mapHeight: c.map?.height ?? DEFAULT_MAP_HEIGHT,
    agents: String(c.n_agents ?? 40),
    ticks: String(c.n_ticks ?? run.n_ticks),
    distanceRule: c.distance_rule ?? true,
    disruptions: (c.disruptions ?? []).map((d, i) => ({
      key: i + 1,
      kind: d.kind,
      tiles: d.tiles ?? [],
      placeId: d.place_id ?? null,
      severity: String(d.severity),
      startTick: String(d.start_tick),
      duration: String(d.duration),
    })),
    decider,
    model: run.model ?? '',
    activation: c.decision?.activation ?? 'gated',
    memory: c.decision?.memory ?? true,
  };
}

const MAP_SIZES = [
  { label: 'Small', width: 31, height: 21 },
  { label: 'Standard', width: DEFAULT_MAP_WIDTH, height: DEFAULT_MAP_HEIGHT },
  { label: 'Large', width: 51, height: 41 },
];

const NEW_DISRUPTION = { severity: '0.8', startTick: '8', duration: '40' };

/** What the next click on the map does. */
type Tool =
  | { kind: 'place' }
  | { kind: 'closure'; start: number | null; moving: number | null }
  | { kind: 'move'; key: number };

interface Props {
  draft: SetupDraft;
  onChange: (draft: SetupDraft) => void;
  onStarted: (runId: string) => void;
  respondents: 'synthetic' | 'real' | null;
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

/** Road tiles of the straight run from one tile to another, or null if it is not a road. */
function straightRun(map: CityMap, from: number, to: number): number[] | null {
  const [ax, ay] = [from % map.width, Math.floor(from / map.width)];
  const [bx, by] = [to % map.width, Math.floor(to / map.width)];
  if (ax !== bx && ay !== by) return null;
  const tiles: number[] = [];
  const stepX = Math.sign(bx - ax);
  const stepY = Math.sign(by - ay);
  for (let x = ax, y = ay; ; x += stepX, y += stepY) {
    const tile = y * map.width + x;
    if (map.tiles[tile] !== TILE_ROAD) return null;
    tiles.push(tile);
    if (x === bx && y === by) return tiles;
  }
}

export default function SetupPanel({ draft, onChange, onStarted, respondents }: Props) {
  const [map, setMap] = useState<CityMap | null>(null);
  const [mapError, setMapError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [models, setModels] = useState<ModelList | null>(null);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [tool, setTool] = useState<Tool>({ kind: 'place' });
  const [toolError, setToolError] = useState<string | null>(null);
  const [developer, setDeveloper] = useState(draft.decider === 'rule' || draft.decider === 'scripted');

  const mapSeed = Number(draft.mapSeed);
  const mapSeedValid = draft.mapSeed.trim() !== '' && Number.isInteger(mapSeed) && mapSeed >= 0;

  useEffect(() => {
    if (!mapSeedValid) return;
    let cancelled = false;
    setMapError(null);
    fetchMap(mapSeed, draft.mapWidth, draft.mapHeight)
      .then((m) => !cancelled && setMap(m))
      .catch((e: Error) => !cancelled && setMapError(plainError(e.message)));
    return () => {
      cancelled = true;
    };
  }, [mapSeed, mapSeedValid, draft.mapWidth, draft.mapHeight]);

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

  /** The tiles a disruption occupies on the map. */
  function tilesOf(d: DraftDisruption): number[] {
    if (d.placeId === null) return d.tiles;
    const building = map?.places.find((p) => p.place_id === d.placeId)?.building;
    return building === undefined ? [] : [building];
  }

  const marks: MapMark[] = useMemo(() => {
    const placed = draft.disruptions.map((d) => ({ kind: d.kind, tiles: tilesOf(d), active: true }));
    if (tool.kind === 'closure' && tool.start !== null) {
      placed.push({ kind: 'road_closure', tiles: [tool.start], active: false });
    }
    return placed;
  }, [draft.disruptions, tool, map]);

  function update(patch: Partial<SetupDraft>) {
    onChange({ ...draft, ...patch });
  }

  function updateDisruption(key: number, patch: Partial<DraftDisruption>) {
    update({ disruptions: draft.disruptions.map((d) => (d.key === key ? { ...d, ...patch } : d)) });
  }

  function removeDisruption(key: number) {
    update({ disruptions: draft.disruptions.filter((d) => d.key !== key) });
  }

  function nextKey(): number {
    return Math.max(0, ...draft.disruptions.map((d) => d.key)) + 1;
  }

  function placeClosure(tile: number, closure: Extract<Tool, { kind: 'closure' }>) {
    if (!map) return;
    if (map.tiles[tile] !== TILE_ROAD) {
      setToolError('A road closure goes on a road. Click a road tile.');
      return;
    }
    if (closure.start === null) {
      setToolError(null);
      setTool({ ...closure, start: tile });
      return;
    }
    const tiles = straightRun(map, closure.start, tile);
    if (!tiles || tiles.length < 2) {
      setToolError('Click another tile on the same straight road, with only road between the two.');
      return;
    }
    setToolError(null);
    setTool({ kind: 'place' });
    if (closure.moving !== null) {
      updateDisruption(closure.moving, { tiles });
    } else {
      update({
        disruptions: [
          ...draft.disruptions,
          { key: nextKey(), kind: 'road_closure', tiles, placeId: null, ...NEW_DISRUPTION },
        ],
      });
    }
  }

  function moveTo(tile: number, key: number) {
    if (!map) return;
    const d = draft.disruptions.find((x) => x.key === key);
    if (!d) return;
    if (d.kind === 'construction') {
      const placeId = placeByBuilding.get(tile);
      if (placeId === undefined) {
        setToolError('Construction goes on a building. Click a building.');
        return;
      }
      updateDisruption(key, { placeId });
    } else {
      if (map.tiles[tile] !== TILE_ROAD) {
        setToolError('A roadblock goes on a road. Click a road tile.');
        return;
      }
      updateDisruption(key, { tiles: [tile] });
    }
    setToolError(null);
    setTool({ kind: 'place' });
  }

  function handleTileClick(tile: number) {
    if (!map) return;
    if (tool.kind === 'closure') {
      placeClosure(tile, tool);
      return;
    }
    if (tool.kind === 'move') {
      moveTo(tile, tool.key);
      return;
    }
    setToolError(null);
    const existing = draft.disruptions.find((d) => tilesOf(d).includes(tile));
    if (existing) {
      removeDisruption(existing.key);
      return;
    }
    const kind = map.tiles[tile];
    if (kind !== TILE_ROAD && kind !== TILE_BUILDING) return;
    const placeId = kind === TILE_BUILDING ? (placeByBuilding.get(tile) ?? null) : null;
    if (kind === TILE_BUILDING && placeId === null) return;
    update({
      disruptions: [
        ...draft.disruptions,
        {
          key: nextKey(),
          kind: kind === TILE_ROAD ? 'roadblock' : 'construction',
          tiles: kind === TILE_ROAD ? [tile] : [],
          placeId,
          ...NEW_DISRUPTION,
        },
      ],
    });
  }

  function startMove(d: DraftDisruption) {
    setToolError(null);
    setTool(d.kind === 'road_closure' ? { kind: 'closure', start: null, moving: d.key } : { kind: 'move', key: d.key });
  }

  function handleMapChange(patch: Partial<SetupDraft>) {
    // Disruptions name tiles and places of one map, so a new map clears them.
    setTool({ kind: 'place' });
    setToolError(null);
    update({ ...patch, disruptions: [] });
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    let body: RunRequest;
    try {
      body = {
        name: draft.name.trim() || null,
        seed: toInt(draft.seed, 'Seed'),
        map_seed: toInt(draft.mapSeed, 'Map seed'),
        map_width: draft.mapWidth,
        map_height: draft.mapHeight,
        agents: toInt(draft.agents, 'Residents'),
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
            : { ...base, tiles: d.tiles };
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
      const prefix = e instanceof ApiError && e.status === 422 ? 'Check these fields: ' : '';
      setError(prefix + plainError((e as Error).message));
    } finally {
      setSubmitting(false);
    }
  }

  function placeText(d: DraftDisruption): string {
    if (!map) return '';
    const tile = tilesOf(d)[0];
    if (tile === undefined) return '';
    const zone = ZONE_NAMES[map.zones[tile]] ?? 'unknown area';
    if (d.kind === 'road_closure') return `${d.tiles.length} road tiles, ${zone.toLowerCase()}`;
    return zone;
  }

  function whenText(d: DraftDisruption): string {
    const start = Number(d.startTick);
    const duration = Number(d.duration);
    if (d.startTick.trim() === '' || !Number.isInteger(start) || start < 0) return '';
    if (d.duration.trim() === '' || !Number.isInteger(duration) || duration < 1) return tickLabel(start);
    const days = duration / 4;
    return `${tickLabel(start)}, for ${days === 1 ? '1 day' : `${days} days`}`;
  }

  const ticks = Number(draft.ticks);
  const toolNote =
    tool.kind === 'closure'
      ? tool.start === null
        ? 'Click where the closed stretch of road starts.'
        : 'Now click where it ends, on the same straight road.'
      : tool.kind === 'move'
        ? 'Click the new place for this disruption.'
        : null;

  return (
    <form className="setup" onSubmit={handleSubmit}>
      <section className="card setup-fields">
        <h2>Run setup</h2>
        <label>
          Name (optional)
          <input
            value={draft.name}
            maxLength={80}
            placeholder="For example, Scenario A"
            onChange={(e) => update({ name: e.target.value })}
          />
        </label>
        <div className="field-grid" style={{ marginTop: '0.6rem' }}>
          <label>
            Seed
            <input inputMode="numeric" value={draft.seed} onChange={(e) => update({ seed: e.target.value })} />
            <span className="field-hint">Picks the residents. The same number gives the same residents.</span>
          </label>
          <label>
            Map seed
            <input inputMode="numeric" value={draft.mapSeed} onChange={(e) => handleMapChange({ mapSeed: e.target.value })} />
            <span className="field-hint">Picks the town layout. The same number gives the same map.</span>
          </label>
          <label>
            Residents
            <input inputMode="numeric" value={draft.agents} onChange={(e) => update({ agents: e.target.value })} />
            <span className="field-hint">
              {respondents === 'real'
                ? 'How many live in the town, each copied from a survey response.'
                : respondents === 'synthetic'
                  ? 'How many live in the town. These are made-up test residents.'
                  : 'How many live in the town.'}
            </span>
          </label>
          <label>
            Ticks
            <input inputMode="numeric" value={draft.ticks} onChange={(e) => update({ ticks: e.target.value })} />
            <span className="field-hint">
              How long it runs. 4 ticks make a day
              {Number.isInteger(ticks) && ticks > 0 ? `, so this is ${ticks / 4} days.` : '.'}
            </span>
          </label>
          <label>
            Map size
            <select
              value={`${draft.mapWidth}x${draft.mapHeight}`}
              onChange={(e) => {
                const [width, height] = e.target.value.split('x').map(Number);
                handleMapChange({ mapWidth: width, mapHeight: height });
              }}
            >
              {MAP_SIZES.map((s) => (
                <option key={s.label} value={`${s.width}x${s.height}`}>
                  {s.label} ({s.width} by {s.height})
                </option>
              ))}
            </select>
            <span className="field-hint">A new size or map seed clears the disruptions.</span>
          </label>
        </div>
        <label className="decider">
          Who decides
          <select value={draft.decider} onChange={(e) => update({ decider: e.target.value as RequestDecider })}>
            <option value="none">{DECIDER_LABELS.none}</option>
            <option value="live">{DECIDER_LABELS.live}</option>
            {(developer || draft.decider === 'rule') && <option value="rule">{DECIDER_LABELS.rule}</option>}
            {(developer || draft.decider === 'scripted') && <option value="scripted">{DECIDER_LABELS.scripted}</option>}
          </select>
          <span className="field-hint">
            {draft.decider === 'none' && 'Residents get upset according to how close they are. Quick, and costs nothing.'}
            {live && 'Each resident decides for themselves using the AI model. Slower, and each run costs money.'}
          </span>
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
              <p className="hint">Each run stops if it reaches the ${models.spend_cap_usd.toFixed(2)} spending limit.</p>
            )}
          </>
        )}
        <details
          className="advanced"
          open={developer}
          onToggle={(e) => setDeveloper((e.currentTarget as HTMLDetailsElement).open)}
        >
          <summary>Developer options</summary>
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
            <>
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
            </>
          )}
        </details>
      </section>

      <section className="card setup-map">
        <h2>Map</h2>
        <p className="hint">
          Click a road to add a roadblock. Click a building to add construction. Click either again to remove it.
        </p>
        <div className="tool-row">
          <button
            type="button"
            className={tool.kind === 'closure' ? 'small active' : 'small'}
            onClick={() => {
              setToolError(null);
              setTool(tool.kind === 'closure' ? { kind: 'place' } : { kind: 'closure', start: null, moving: null });
            }}
          >
            Close a stretch of road
          </button>
          {tool.kind !== 'place' && (
            <button
              type="button"
              className="link small-text"
              onClick={() => {
                setToolError(null);
                setTool({ kind: 'place' });
              }}
            >
              Cancel
            </button>
          )}
        </div>
        {toolNote && <p className="tool-note">{toolNote}</p>}
        {toolError && (
          <p className="bad small-text" role="alert">
            {toolError}
          </p>
        )}
        {mapError && <p className="bad">Map not available: {mapError}</p>}
        {!mapSeedValid && <p className="bad">Map seed must be a whole number, 0 or more.</p>}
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
        {draft.disruptions.length === 0 && (
          <p className="hint">None yet. Click the map to add one, or press Run to see a town with no disruption.</p>
        )}
        <ul className="disruption-list">
          {draft.disruptions.map((d) => (
            <li key={d.key}>
              <div className="disruption-head">
                <strong>{KIND_LABELS[d.kind]}</strong>
                <span className="muted">{placeText(d)}</span>
                <span style={{ marginLeft: 'auto', display: 'flex', gap: '0.6rem' }}>
                  <button type="button" className="link small-text" onClick={() => startMove(d)}>
                    Move
                  </button>
                  <button type="button" className="link small-text" onClick={() => removeDisruption(d.key)}>
                    Remove
                  </button>
                </span>
              </div>
              <div className="field-row">
                <label>
                  Severity
                  <input
                    type="number" step="0.05" min="0" max="1"
                    value={d.severity}
                    onChange={(e) => updateDisruption(d.key, { severity: e.target.value })}
                  />
                  <span className="field-hint">0 is mild, 1 is severe</span>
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
                  <span className="field-hint">In ticks</span>
                </label>
              </div>
              <p className="hint">{whenText(d)}</p>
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

export function ZoneLegend({ zones = true }: { zones?: boolean }) {
  return (
    <ul className="legend">
      {zones && (
        <>
          <li><span className="swatch zone-inner" />Inner city</li>
          <li><span className="swatch zone-established" />Established suburbs</li>
          <li><span className="swatch zone-outer" />Outer suburbs</li>
        </>
      )}
      <li><span className="swatch mark-block" />Roadblock or closure</li>
      <li><span className="swatch mark-construction" />Construction</li>
    </ul>
  );
}
