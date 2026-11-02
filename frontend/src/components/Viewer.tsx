import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import {
  DEFAULT_MAP_HEIGHT,
  DEFAULT_MAP_WIDTH,
  KIND_LABELS,
  ZONE_NAMES,
  dayOf,
  deciderLabel,
  exportUrl,
  fetchAgents,
  fetchDecisions,
  fetchFrame,
  fetchIndex,
  fetchMap,
  fetchStats,
  isNight,
  mapSeedOf,
  phaseOf,
  plainError,
  renameRun,
  residentsLabel,
  runLabel,
  tickLabel,
  type AgentState,
  type CityMap,
  type DecisionEntry,
  type Frame,
  type IndexSeries,
  type RunStats,
  type RunStatusResponse,
} from '../api';
import DecisionList from './DecisionList';
import IndexChart, { type ChartWindow } from './IndexChart';
import MapCanvas, { type MapDot, type MapMark } from './MapCanvas';
import ResidentPanel from './ResidentPanel';
import { ZoneLegend } from './SetupPanel';

interface Props {
  run: RunStatusResponse;
  onReuse: (run: RunStatusResponse) => void;
  onCompare: () => void;
  onRenamed: (run: RunStatusResponse) => void;
}

const SPEEDS = [1, 2, 4, 8, 16];
const ZONE_SCOPES = ['inner', 'established', 'outer'] as const;

/** Blue (calm) to red at burden 0.5 and above. */
export function burdenColor(burden: number): string {
  const t = Math.max(0, Math.min(1, burden / 0.5));
  const hue = (215 + 145 * t) % 360; // blue through violet to red, avoiding a "good" green midpoint
  return `hsl(${hue.toFixed(0)} 75% 50%)`;
}

interface TickData {
  frame: Frame | null;
  agents: AgentState[];
  decisions: DecisionEntry[];
}

function RunHeader({ run, onReuse, onCompare, onRenamed }: Props) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(run.name ?? '');
  const [error, setError] = useState<string | null>(null);

  async function save(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      const updated = await renameRun(run.run_id, name.trim() || null);
      setEditing(false);
      onRenamed({ ...run, name: updated.name });
    } catch (e) {
      setError(plainError((e as Error).message));
    }
  }

  return (
    <header className="viewer-head">
      <div className="viewer-title">
        {editing ? (
          <form className="rename" onSubmit={save}>
            <input
              aria-label="Run name"
              value={name}
              maxLength={80}
              placeholder="Name this run, for example Scenario A"
              autoFocus
              onChange={(e) => setName(e.target.value)}
            />
            <button type="submit" className="primary small">
              Save name
            </button>
            <button type="button" className="small" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </form>
        ) : (
          <>
            <h2>{runLabel(run)}</h2>
            <button
              type="button"
              className="link small-text"
              onClick={() => {
                setName(run.name ?? '');
                setEditing(true);
              }}
            >
              {run.name ? 'Rename' : 'Name this run'}
            </button>
            <span className="badge">{deciderLabel(run)}</span>
          </>
        )}
        {run.invalid && (
          <span className="badge badge-bad" title="More than 2% of its AI replies were lost">
            invalid
          </span>
        )}
      </div>
      {error && <p className="bad small-text">{error}</p>}
      <div className="viewer-actions">
        <button type="button" onClick={() => onReuse(run)}>
          Reuse settings
        </button>
        <button type="button" onClick={onCompare}>
          Compare runs
        </button>
        <a className="button" href={exportUrl(run.run_id)} download>
          Export data
        </a>
      </div>
    </header>
  );
}

function RunDetails({ run, stats }: { run: RunStatusResponse; stats: RunStats | null }) {
  const disruptions = run.config.disruptions ?? [];
  const decision = run.config.decision;
  return (
    <details className="run-details">
      <summary>Run details</summary>
      <dl className="details-grid">
        <dt>Residents</dt>
        <dd>
          {run.config.n_agents}. {residentsLabel(run.config)}
        </dd>
        <dt>Seed, map seed</dt>
        <dd>
          {run.config.seed}, {mapSeedOf(run.config)}
        </dd>
        <dt>Length</dt>
        <dd>
          {run.n_ticks} ticks ({Math.ceil(run.n_ticks / 4)} days)
        </dd>
        <dt>Disruptions</dt>
        <dd>
          {disruptions.length === 0
            ? 'None'
            : disruptions
                .map(
                  (d) =>
                    `${KIND_LABELS[d.kind]}, severity ${d.severity}, from ${tickLabel(d.start_tick).toLowerCase()} for ${d.duration} ticks`,
                )
                .join('; ')}
        </dd>
        <dt>Who decided</dt>
        <dd>
          {run.model ?? deciderLabel(run)}
          {decision?.activation === 'full' ? ', every resident every tick' : ''}
          {decision?.memory === false ? ', memory off' : ''}
        </dd>
        {stats && run.decider !== 'none' && (
          <>
            <dt>AI replies</dt>
            <dd>
              {stats.decisions} decisions, {(stats.lost_rate * 100).toFixed(1)}% lost, {stats.reflections} reflections,{' '}
              {stats.calls} calls, ${stats.cost.toFixed(4)}
              {stats.output_fallback ? ', plain JSON fallback' : ''}
            </dd>
          </>
        )}
        <dt>Run ID</dt>
        <dd>{run.run_id}</dd>
      </dl>
    </details>
  );
}

export default function Viewer(props: Props) {
  const { run } = props;
  const nTicks = run.status === 'complete' ? run.n_ticks : run.ticks_done;
  const [map, setMap] = useState<CityMap | null>(null);
  const [index, setIndex] = useState<IndexSeries | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(4);
  const [stats, setStats] = useState<RunStats | null>(null);
  const [highlight, setHighlight] = useState<number | null>(null);
  const [showAreas, setShowAreas] = useState(true);
  const hasDecisions = run.decider !== 'none';

  // Per-tick cache of frames and agent states, filled lazily. `version` re-renders on arrival.
  const cache = useRef(new Map<number, TickData>());
  const inflight = useRef(new Set<number>());
  const [version, setVersion] = useState(0);
  const currentRun = useRef(run.run_id);
  const mapSeed = mapSeedOf(run.config);
  const mapWidth = run.config.map?.width ?? DEFAULT_MAP_WIDTH;
  const mapHeight = run.config.map?.height ?? DEFAULT_MAP_HEIGHT;

  useEffect(() => {
    let cancelled = false;
    currentRun.current = run.run_id;
    cache.current = new Map();
    inflight.current = new Set();
    setTick(0);
    setStep(0);
    setPlaying(false);
    setError(null);
    setMap(null);
    setIndex(null);
    setStats(null);
    setHighlight(null);
    if (hasDecisions) {
      fetchStats(run.run_id)
        .then((s) => !cancelled && setStats(s))
        .catch((e: Error) => !cancelled && setError(`Stats: ${e.message}`));
    }
    fetchMap(mapSeed, mapWidth, mapHeight)
      .then((m) => !cancelled && setMap(m))
      .catch((e: Error) => !cancelled && setError(`Map: ${e.message}`));
    fetchIndex(run.run_id)
      .then((s) => !cancelled && setIndex(s))
      .catch((e: Error) => !cancelled && setError(`Index: ${e.message}`));
    return () => {
      cancelled = true;
    };
  }, [run.run_id, mapSeed, mapWidth, mapHeight, hasDecisions]);

  const ensure = useCallback(
    (t: number) => {
      if (t < 0 || t >= nTicks || cache.current.has(t) || inflight.current.has(t)) return;
      const runId = run.run_id;
      inflight.current.add(t);
      Promise.all([
        fetchFrame(runId, t),
        fetchAgents(runId, t),
        hasDecisions ? fetchDecisions(runId, t) : Promise.resolve([]),
      ])
        .then(([frame, agents, decisions]) => {
          if (runId !== currentRun.current) return;
          const sorted = [...agents].sort((a, b) => a.agent_id - b.agent_id);
          cache.current.set(t, { frame, agents: sorted, decisions });
          setVersion((v) => v + 1);
        })
        .catch((e: Error) => runId === currentRun.current && setError(`Tick ${t}: ${e.message}`))
        .finally(() => inflight.current.delete(t));
    },
    [run.run_id, nTicks, hasDecisions],
  );

  useEffect(() => {
    ensure(tick);
    ensure(tick + 1);
    if (playing) ensure(tick + 2);
  }, [tick, playing, ensure]);

  const data = cache.current.get(tick);
  const nSteps = data?.frame ? Math.max(1, data.frame.steps.length) : 1;
  const night = isNight(tick);

  const advance = useCallback((): boolean => {
    if (step + 1 < nSteps) {
      setStep(step + 1);
      return true;
    }
    if (tick + 1 < nTicks) {
      setTick(tick + 1);
      setStep(0);
      return true;
    }
    return false;
  }, [step, nSteps, tick, nTicks]);

  function back() {
    if (step > 0) {
      setStep(step - 1);
    } else if (tick > 0) {
      const prev = cache.current.get(tick - 1);
      setTick(tick - 1);
      setStep(prev?.frame ? Math.max(0, prev.frame.steps.length - 1) : 0);
    }
  }

  function seek(t: number) {
    setTick(t);
    setStep(0);
  }

  // Playback: advance one step per interval, waiting while the next tick is still loading.
  useEffect(() => {
    if (!playing) return;
    const id = window.setTimeout(() => {
      const needsNext = step + 1 >= nSteps;
      if (!data || (needsNext && tick + 1 < nTicks && !cache.current.has(tick + 1))) return;
      if (!advance()) setPlaying(false);
    }, 1000 / speed);
    return () => window.clearTimeout(id);
  }, [playing, speed, step, tick, nSteps, nTicks, data, advance, version]);

  const disruptions = useMemo(() => run.config.disruptions ?? [], [run.config]);

  const marks: MapMark[] = useMemo(() => {
    if (!map) return [];
    return disruptions.map((d) => {
      const tiles =
        d.kind === 'construction' && d.place_id != null
          ? [map.places[d.place_id]?.building].filter((t): t is number => t !== undefined)
          : (d.tiles ?? []);
      return { kind: d.kind, tiles, active: d.start_tick <= tick && tick < d.start_tick + d.duration };
    });
  }, [map, disruptions, tick]);

  const dots: MapDot[] = useMemo(() => {
    if (!map || !data) return [];
    const { frame, agents } = data;
    const positions = frame?.steps[Math.min(step, frame.steps.length - 1)];
    return agents.flatMap((a, i): MapDot[] => {
      // At night, or with no frame, everyone is at the place the tick ended in.
      const pos = positions ? positions[i] : -1 - a.place_id;
      if (pos === undefined) return [];
      const tile = pos >= 0 ? pos : map.places[-1 - pos]?.building;
      return tile === undefined ? [] : [{ tile, color: burdenColor(a.burden), id: a.agent_id }];
    });
  }, [map, data, step]);

  // Each zone's index at this tick, for the area view.
  const zoneValues = useMemo(() => {
    if (!index) return null;
    const values = ZONE_SCOPES.map((scope) => index[scope].find(([t]) => t === tick)?.[1]);
    return values.every((v): v is number => v !== undefined) ? values : null;
  }, [index, tick]);
  const strongest = zoneValues ? zoneValues.indexOf(Math.max(...zoneValues)) : -1;
  // Compared as shown, so an area is only named most upset when its number alone reads highest.
  const hasStrongest =
    zoneValues !== null && zoneValues.filter((v) => v.toFixed(1) === zoneValues[strongest].toFixed(1)).length === 1;

  const windows: ChartWindow[] = disruptions.map((d) => ({ start: d.start_tick, end: d.start_tick + d.duration }));
  const travelling = data ? data.agents.filter((a) => a.travelled).length : null;

  if (nTicks < 1) {
    return <p className="card">This run has no ticks to show.</p>;
  }

  return (
    <div className="viewer">
      <RunHeader {...props} />
      {run.status === 'stopped' && (
        <p className="run-notice">
          This run was stopped after {run.ticks_done} of {run.n_ticks} ticks, so it is not complete. You can replay what
          it finished, but it cannot be compared.
        </p>
      )}
      <RunDetails run={run} stats={stats} />
      <section className="card viewer-map">
        <div className="viewer-status" aria-live="polite">
          <span><strong>Day {dayOf(tick)}</strong>, {phaseOf(tick).toLowerCase()}</span>
          <span>Tick {tick} of {nTicks - 1}</span>
          <span>{night ? 'Night: residents stay home' : `Step ${step + 1} of ${nSteps}`}</span>
        </div>
        {error && <p className="bad">{error}</p>}
        {map ? (
          <MapCanvas
            map={map}
            marks={marks}
            dots={dots}
            highlight={highlight}
            zoneValues={showAreas ? zoneValues : null}
            onDotClick={setHighlight}
            label={`Town map at tick ${tick}, step ${step + 1}`}
          />
        ) : (
          !error && <p>Loading map…</p>
        )}
        {!data && <p className="hint">Loading tick {tick}…</p>}
        <div className="controls">
          <button type="button" onClick={back} disabled={tick === 0 && step === 0} aria-label="Step back">
            ◀
          </button>
          <button type="button" className="primary" onClick={() => setPlaying(!playing)}>
            {playing ? 'Pause' : 'Play'}
          </button>
          <button type="button" onClick={() => advance()} disabled={!data} aria-label="Step forward">
            ▶
          </button>
          <label className="speed">
            Speed
            <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
              {SPEEDS.map((s) => (
                <option key={s} value={s}>{s} {s === 1 ? 'step' : 'steps'} a second</option>
              ))}
            </select>
          </label>
        </div>
        <label className="slider">
          <span>Tick</span>
          <input
            type="range"
            min={0}
            max={nTicks - 1}
            value={tick}
            onChange={(e) => seek(Number(e.target.value))}
          />
        </label>
        {showAreas && zoneValues && (
          <ul className="area-strip" aria-label="How upset each area is at this moment">
            {zoneValues.map((value, zone) => (
              <li key={zone} className={hasStrongest && zone === strongest ? 'strongest' : undefined}>
                {ZONE_NAMES[zone]}
                <span className="num">{value.toFixed(1)}</span>
                {hasStrongest && zone === strongest ? 'Most upset now' : ' '}
              </li>
            ))}
          </ul>
        )}
        <label className="toggle compact">
          <input type="checkbox" checked={showAreas} onChange={(e) => setShowAreas(e.target.checked)} />
          Shade each area by how upset it is
        </label>
        {showAreas ? (
          <>
            <ZoneLegend zones={false} />
            <div className="burden-scale">
              <span>Area: calm</span>
              <span className="area-ramp" />
              <span>very upset</span>
            </div>
          </>
        ) : (
          <ZoneLegend />
        )}
        <div className="burden-scale">
          <span>Resident: calm</span>
          <span className="burden-ramp" />
          <span>very upset</span>
        </div>
        {data && (
          <p className="hint">
            {travelling} of {data.agents.length} residents made a trip at this moment. Click a resident on the map to see
            their history.
          </p>
        )}
      </section>
      <div className="viewer-side">
        <section className="card viewer-chart">
          {index ? (
            <IndexChart series={index} nTicks={nTicks} tick={tick} windows={windows} onSeek={seek} />
          ) : (
            !error && <p>Loading index…</p>
          )}
        </section>
        {highlight !== null && (
          <ResidentPanel
            key={highlight}
            runId={run.run_id}
            agentId={highlight}
            tick={tick}
            nTicks={nTicks}
            windows={windows}
            map={map}
            onSeek={seek}
            onClose={() => setHighlight(null)}
          />
        )}
        <DecisionList
          decisions={data ? data.decisions : null}
          hasDecisions={hasDecisions}
          selected={highlight}
          onSelect={setHighlight}
          map={map}
        />
      </div>
    </div>
  );
}
