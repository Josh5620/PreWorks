import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  dayOf,
  deciderLabel,
  fetchAgents,
  fetchDecisions,
  fetchFrame,
  fetchIndex,
  fetchMap,
  fetchStats,
  isNight,
  mapSeedOf,
  phaseOf,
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
import { ZoneLegend } from './SetupPanel';

interface Props {
  run: RunStatusResponse;
}

const SPEEDS = [1, 2, 4, 8, 16];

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

function RunHeader({ run, stats }: { run: RunStatusResponse; stats: RunStats | null }) {
  return (
    <header className="viewer-head">
      <h2 className="run-id">{run.run_id}</h2>
      <span className="badge">{deciderLabel(run)}</span>
      {run.invalid && (
        <span className="badge badge-bad" title="More than 2% of its decisions were lost (D7)">
          invalid
        </span>
      )}
      {stats && run.decider !== 'none' && (
        <span className="muted small-text">
          {stats.decisions} decisions · {(stats.lost_rate * 100).toFixed(1)}% lost · {stats.reflections}{' '}
          reflections · {stats.calls} calls · ${stats.cost.toFixed(4)}
          {stats.output_fallback ? ' · JSON-mode fallback' : ''}
        </span>
      )}
    </header>
  );
}

export default function Viewer({ run }: Props) {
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
  const hasDecisions = run.decider !== 'none';

  // Per-tick cache of frames and agent states, filled lazily. `version` re-renders on arrival.
  const cache = useRef(new Map<number, TickData>());
  const inflight = useRef(new Set<number>());
  const [version, setVersion] = useState(0);
  const currentRun = useRef(run.run_id);
  const mapSeed = mapSeedOf(run.config);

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
    fetchMap(mapSeed)
      .then((m) => !cancelled && setMap(m))
      .catch((e: Error) => !cancelled && setError(`Map: ${e.message}`));
    fetchIndex(run.run_id)
      .then((s) => !cancelled && setIndex(s))
      .catch((e: Error) => !cancelled && setError(`Index: ${e.message}`));
    return () => {
      cancelled = true;
    };
  }, [run.run_id, mapSeed, hasDecisions]);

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

  const windows: ChartWindow[] = disruptions.map((d) => ({ start: d.start_tick, end: d.start_tick + d.duration }));

  const meanBurden = data && data.agents.length
    ? data.agents.reduce((sum, a) => sum + a.burden, 0) / data.agents.length
    : null;
  const travelling = data ? data.agents.filter((a) => a.travelled).length : null;

  if (nTicks < 1) {
    return <p className="card">This run has no ticks to show.</p>;
  }

  return (
    <div className="viewer">
      <RunHeader run={run} stats={stats} />
      <section className="card viewer-map">
        <div className="viewer-status" aria-live="polite">
          <span><strong>Day {dayOf(tick)}</strong> · {phaseOf(tick)}</span>
          <span>Tick {tick} of {nTicks - 1}</span>
          <span>{night ? 'Night: agents at home, no movement' : `Step ${step + 1} of ${nSteps}`}</span>
        </div>
        {error && <p className="bad">{error}</p>}
        {map ? (
          <MapCanvas
            map={map}
            marks={marks}
            dots={dots}
            highlight={highlight}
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
                <option key={s} value={s}>{s} steps/s</option>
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
            onChange={(e) => {
              setTick(Number(e.target.value));
              setStep(0);
            }}
          />
        </label>
        <ZoneLegend />
        <div className="burden-scale">
          <span>Calm</span>
          <span className="burden-ramp" />
          <span>Burden 0.5 or more</span>
        </div>
        {data && (
          <p className="hint">
            Mean burden {meanBurden === null ? '–' : meanBurden.toFixed(2)} · {travelling} of {data.agents.length} agents
            travelled this tick
          </p>
        )}
      </section>
      <div className="viewer-side">
        <section className="card viewer-chart">
          {index ? (
            <IndexChart series={index} nTicks={nTicks} tick={tick} windows={windows} onSeek={(t) => { setTick(t); setStep(0); }} />
          ) : (
            !error && <p>Loading index…</p>
          )}
        </section>
        <DecisionList
          decisions={data ? data.decisions : null}
          hasDecisions={hasDecisions}
          selected={highlight}
          onSelect={setHighlight}
        />
      </div>
    </div>
  );
}
