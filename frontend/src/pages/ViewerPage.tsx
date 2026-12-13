import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  dayOf,
  exportUrl,
  fetchAgents,
  fetchIndex,
  fetchMapFor,
  fetchRun,
  fetchStats,
  isNight,
  phaseOf,
  placeLabel,
  plainError,
  plainRefs,
  runLabel,
  stopRun,
  tickLabel,
  type CityMap,
  type RunStats,
  type RunStatusResponse,
} from '../api';
import { href, rememberRun } from '../router';
import { disruptionAt, isActive, manhattan, placesById, xyOf } from '../lib/geometry';
import { nearName } from '../lib/names';
import { FIRST_NIGHT } from '../lib/peek';
import { heatShown, worstHome } from '../lib/upset';
import { blocksText, durationText, latestQuote, indexText } from '../lib/words';
import { useBandExtra } from '../ui/Band';
import { Icon } from '../ui/Icons';
import { Menu } from '../ui/Menu';
import { ErrText, InlineConfirm, Progress } from '../ui/kit';
import { useToast } from '../ui/toast';
import MapStage, { type Insets } from '../viewer/MapStage';
import TimeBar, { SPEEDS } from '../viewer/TimeBar';
import ResidentsPanel from '../viewer/ResidentsPanel';
import DisruptionList from '../viewer/DisruptionList';
import { HeatKey, RunDetails, UpsetKeys, usePopover } from '../viewer/Popovers';
import { useTickData } from '../viewer/useTickData';
import { useResident } from '../viewer/useResident';
import '../styles/viewer.css';

const STEPS = 60;
const LAST_STEP = STEPS - 0.001;
const UPSET = 0.5;
// The map fills its whole cell; the town stats sit in a strip above it.
const INSETS: Insets = { top: 8, right: 8, bottom: 40, left: 8 };

/** The nearest disruption to a spot, as "the Elm Road closure". */
function nearestKind(map: CityMap, at: [number, number], list: NonNullable<RunStatusResponse['config']['disruptions']>) {
  let near: { d: number; kind: string } | null = null;
  for (const d of list) {
    const xy = disruptionAt(map, d);
    if (!xy) continue;
    const dist = manhattan(at, xy);
    if (!near || dist < near.d) near = { d: dist, kind: nearName(map, d) };
  }
  return near;
}

/** The viewer for one run: the map, the signs, the residents panel and the time bar. */
export default function ViewerPage({ runId }: { runId: string }) {
  const say = useToast();
  const [run, setRun] = useState<RunStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [map, setMap] = useState<CityMap | null>(null);
  const [index, setIndex] = useState<number[]>([]);
  const [noIndex, setNoIndex] = useState(false);
  const [stats, setStats] = useState<RunStats | null>(null);
  const [homes, setHomes] = useState<Map<number, number> | null>(null);
  const [ids, setIds] = useState<number[]>([]);
  const [pos, setPos] = useState({ t: 0, s: 0 });
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(8);
  const [selected, setSelected] = useState<number | null>(null);
  const [side, setSide] = useState<'residents' | 'disruptions'>('residents');
  const [holding, setHolding] = useState(false);
  const [heldTick, setHeldTick] = useState<number | null>(null);
  const [focusKey, setFocusKey] = useState(0);
  const [announce, setAnnounce] = useState('');
  const [heatView, setHeatView] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  const posRef = useRef(pos);
  posRef.current = pos;

  const done = run?.ticks_done ?? 0;
  const nTicks = run?.n_ticks ?? 0;
  const isLive = run?.status === 'running' || run?.status === 'pending';
  // A run's config never changes, so polling the run must not redraw everything.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const disruptions = useMemo(() => run?.config.disruptions ?? [], [run?.run_id]);
  const data = useTickData(runId, done);

  // The run, then its map and AI accounting.
  useEffect(() => {
    let gone = false;
    fetchRun(runId)
      .then((r) => {
        if (gone) return;
        setRun(r);
        rememberRun(runId);
      })
      .catch((e: Error) => !gone && setError(plainError(e.message)));
    return () => {
      gone = true;
    };
  }, [runId]);

  // While the run is written, ask for it every second; note how fast quarter-days arrive.
  const [wasLive, setWasLive] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);
  const rate = useRef<{ t0: number; d0: number; t1: number; d1: number } | null>(null);
  useEffect(() => {
    if (!isLive) return;
    setWasLive(true);
    let gone = false;
    const id = window.setInterval(() => {
      fetchRun(runId)
        .then((r) => {
          if (gone) return;
          const now = performance.now();
          if (!rate.current) rate.current = { t0: now, d0: r.ticks_done, t1: now, d1: r.ticks_done };
          else if (r.ticks_done > rate.current.d1) rate.current = { ...rate.current, t1: now, d1: r.ticks_done };
          setRun(r);
        })
        .catch(() => {});
    }, 1000);
    return () => {
      gone = true;
      window.clearInterval(id);
    };
  }, [isLive, runId]);

  const stop = async () => {
    setConfirmStop(false);
    setStopping(true);
    try {
      setRun(await stopRun(runId));
    } catch (e) {
      setStopping(false);
      say(plainError((e as Error).message));
    }
  };

  const runIdLoaded = run?.run_id;
  useEffect(() => {
    if (!run) return;
    let gone = false;
    fetchMapFor(run.config)
      .then((m) => !gone && setMap(m))
      .catch((e: Error) => !gone && setError(plainError(e.message)));
    return () => {
      gone = true;
    };
    // Once per run: the map doesn't change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runIdLoaded]);

  const status = run?.status;
  useEffect(() => {
    if (!run || run.decider === 'none') return;
    let gone = false;
    fetchStats(run.run_id)
      .then((s) => !gone && setStats(s))
      .catch(() => {});
    return () => {
      gone = true;
    };
    // The AI accounting is final once the run ends.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runIdLoaded, status]);

  // The index over the run, and who lives where (a resident's home is where they are on the first night).
  useEffect(() => {
    if (!runIdLoaded || done === 0) return;
    let gone = false;
    fetchIndex(runIdLoaded)
      .then((ix) => {
        if (gone) return;
        const out: number[] = [];
        for (const [t, v] of ix.all) out[t] = v;
        setIndex(out);
        setNoIndex(false);
      })
      .catch(() => !gone && setNoIndex(true));
    if (!homes) {
      const t = Math.min(FIRST_NIGHT, done - 1);
      fetchAgents(runIdLoaded, t)
        .then((list) => {
          if (gone) return;
          setIds(list.map((a) => a.agent_id).sort((a, b) => a - b));
          if (t === FIRST_NIGHT) setHomes(new Map(list.map((a) => [a.agent_id, a.place_id])));
        })
        .catch(() => {});
    }
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runIdLoaded, done]);

  const peak = useMemo(() => {
    let best: number | null = null;
    index.forEach((v, t) => {
      if (best === null || v > index[best]) best = t;
    });
    return best;
  }, [index]);

  // A live run opens on its newest quarter-day and plays; paused on the newest, it moves on as each one lands.
  const lastDone = useRef(0);
  useEffect(() => {
    const before = lastDone.current;
    lastDone.current = done;
    if (!isLive || done === 0) return;
    if (before === 0) {
      setPos({ t: done - 1, s: 0 });
      setPlaying(true);
    } else if (done > before && !playing && posRef.current.t === before - 1) setPos({ t: done - 1, s: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [done]);

  // Keep the shown quarter-day and the next two loaded.
  useEffect(() => {
    for (let k = 0; k < 3; k++) data.ensure(pos.t + k);
  }, [pos.t, data]);

  // The heat view: every quarter-day up to the shown one, loaded once and added up (null until all are in).
  useEffect(() => {
    if (heatView) for (let t = 0; t <= pos.t; t++) data.ensure(t);
  }, [heatView, pos.t, data]);
  // the last full total, kept on screen while a newly landed quarter-day loads
  const lastHeat = useRef<{ t: number; total: Map<number, number> } | null>(null);
  const heat = useMemo(() => {
    if (!heatView) return null;
    const shown = heatShown(Array.from({ length: pos.t + 1 }, (_, t) => (data.get(t) ?? undefined)?.frame), lastHeat.current);
    if (!shown.loading) lastHeat.current = { t: shown.t, total: shown.total! };
    return shown;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [heatView, pos.t, data.version]);

  const cur = data.get(pos.t);
  const panelTick = heldTick ?? pos.t;
  const panelData = data.get(panelTick);
  const places = useMemo(() => (map ? placesById(map) : null), [map]);

  // Hold the decisions list still while the pointer or focus is in the panel during playback.
  useEffect(() => {
    if (!holding || !playing) setHeldTick(null);
    else setHeldTick((h) => h ?? posRef.current.t);
  }, [holding, playing]);

  // A finished run opens paused on its worst moment; pressing play then starts from the beginning,
  // unless the reader has moved somewhere else first.
  const opened = useRef(false);
  const fromStart = useRef(false);
  const clamp = useCallback((t: number) => Math.max(0, Math.min(done - 1, t)), [done]);
  const seek = useCallback(
    (t: number, s = 0) => {
      fromStart.current = false;
      const tt = clamp(t);
      setPos({ t: tt, s });
      setHeldTick((h) => (h === null ? null : tt));
    },
    [clamp],
  );
  const tell = useCallback(
    (t: number) => setAnnounce(`${tickLabel(t)}. Disruption index ${indexText(index[t] ?? 0)} of 10.`),
    [index],
  );
  const jump = useCallback(
    (t: number) => {
      setPlaying(false);
      seek(t);
      tell(clamp(t));
    },
    [seek, tell, clamp],
  );

  const togglePlay = useCallback(() => {
    if (playing) {
      setPlaying(false);
      tell(posRef.current.t);
      return;
    }
    const p = posRef.current;
    if (fromStart.current || (p.t >= done - 1 && (isNight(p.t) || p.s >= LAST_STEP))) setPos({ t: 0, s: 0 });
    fromStart.current = false;
    setPlaying(true);
  }, [playing, done, tell]);

  useEffect(() => {
    if (opened.current || !run) return;
    if (isLive) opened.current = true;
    else if (peak !== null) {
      opened.current = true;
      jump(peak);
      fromStart.current = true;
    }
  }, [run, isLive, peak, jump]);

  // Playback: steps advance with time, a night holds briefly, and it waits when the next quarter-day isn't loaded.
  // The loop reads the latest values through a ref so it only restarts on play, pause or a new speed.
  const saidEnd = useRef(false);
  const live = useRef({ run, done, data, peak, index, say, jump });
  live.current = { run, done, data, peak, index, say, jump };
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    let night = 0;
    const loop = (now: number) => {
      const { run, done, data, peak, index, say, jump } = live.current;
      if (!run) return;
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      const p = posRef.current;
      let { t, s } = p;
      let next = false;
      if (isNight(t)) {
        night += dt;
        next = night >= (0.9 * 8) / speed;
      } else {
        s = Math.min(LAST_STEP, s + speed * dt);
        next = s >= LAST_STEP;
      }
      if (next && t + 1 >= done && (run.status === 'running' || run.status === 'pending')) {
        // Live: wait at the newest quarter-day for the next one.
        if (s !== p.s) setPos({ t, s });
        raf = requestAnimationFrame(loop);
        return;
      }
      if (next && t + 1 >= done) {
        setPos({ t, s: isNight(t) ? 0 : LAST_STEP });
        setPlaying(false);
        if (run.status === 'complete' && peak !== null && !saidEnd.current) {
          saidEnd.current = true;
          say(`End of the run. The worst moment was ${tickLabel(peak).toLowerCase()}, index ${indexText(index[peak] ?? 0)} of 10.`, {
            label: 'Jump there',
            run: () => jump(peak),
          });
        }
        return;
      }
      if (next && data.get(t + 1)) {
        night = 0;
        setPos({ t: t + 1, s: 0 });
      } else {
        if (next) data.ensure(t + 1);
        if (s !== p.s) setPos({ t, s });
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed]);

  // Closing a resident gives focus back to what opened it, or to the same resident's entry once the list is back.
  const select = useCallback((id: number | null, el?: HTMLElement | null) => {
    if (id !== null) {
      if (el) opener.current = el;
      setSide('residents');
      setSelected(id);
      setFocusKey((k) => k + 1);
      return;
    }
    setSelected(null);
    const o = opener.current;
    opener.current = null;
    requestAnimationFrame(() => {
      const back =
        o && document.contains(o)
          ? o
          : o?.dataset.agent
            ? document.querySelector<HTMLElement>(`.panel .entry[data-agent="${o.dataset.agent}"]`)
            : null;
      if (back) back.focus();
      else setFocusKey((k) => k + 1);
    });
  }, []);
  const pick = useCallback((id: number | null) => {
    if (id !== null) select(id);
  }, [select]);

  // Page keys. Fields and lists keep their own keys; the timeline handles its arrows itself.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
      const el = e.target as HTMLElement;
      if (el.closest('input, textarea, select, [contenteditable="true"], [role="listbox"], .popover')) return;
      const k = e.key;
      if (k === ' ') {
        if (el.closest('button, a, summary')) return;
        e.preventDefault();
        togglePlay();
      } else if (/^[1-4]$/.test(k)) setSpeed(SPEEDS[Number(k) - 1].value);
      else if (k === 'ArrowLeft' || k === 'ArrowRight') {
        e.preventDefault();
        jump(posRef.current.t + (k === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 4 : 1));
      } else if (k === 'Home' || k === 'End') {
        e.preventDefault();
        jump(k === 'Home' ? 0 : done - 1);
      } else if (k === 'Escape' && selected !== null) select(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [togglePlay, jump, done, selected, select]);

  const step = Math.min(STEPS - 1, Math.floor(pos.s));
  const counts = useMemo(() => {
    const agents = cur?.agents ?? [];
    const row = cur?.frame?.steps[step];
    return {
      upset: agents.filter((a) => a.burden >= UPSET).length,
      moving: row ? row.slice(0, agents.length).filter((v) => v >= 0).length : 0,
      total: agents.length || run?.config.n_agents || 0,
    };
  }, [cur, step, run]);

  const burdenNow = useMemo(() => new Map((panelData?.agents ?? []).map((a) => [a.agent_id, a.burden])), [panelData]);

  // Where the picked resident is, in words.
  const where = useMemo(() => {
    if (selected === null || !map || !cur || !places) return '';
    const i = cur.agents.findIndex((a) => a.agent_id === selected);
    const a = cur.agents[i];
    if (!a) return '';
    const q = cur.frame?.steps[step]?.[i];
    let xy: [number, number] | null = null;
    let base: string;
    if (q !== undefined && q >= 0) {
      base = 'On the move';
      xy = xyOf(map, q);
    } else {
      const pid = q !== undefined ? -1 - q : a.place_id;
      base = pid === homes?.get(selected) ? 'Indoors at home' : `Indoors at ${placeLabel(map, pid)}`;
      const place = places.get(pid);
      if (place) xy = xyOf(map, place.building);
    }
    const near = xy ? nearestKind(map, xy, disruptions.filter((d) => isActive(d, pos.t))) : null;
    return near ? `${base}, ${blocksText(near.d)} from ${near.kind}` : base;
  }, [selected, map, cur, places, step, homes, disruptions, pos.t]);

  // Where upset was worst: at the peak, the home whose residents are most upset on average.
  const worst = useMemo(() => {
    if (peak === null || pos.t !== peak || !map || !homes || !places || !cur) return null;
    const placeId = worstHome(cur.agents, homes);
    const place = placeId === null ? undefined : places.get(placeId);
    if (!place) return null;
    const near = nearestKind(map, xyOf(map, place.building), disruptions.filter((d) => isActive(d, pos.t)));
    return { placeId: place.place_id, label: near ? `Most upset: homes near ${near.kind}` : 'Most upset: these homes' };
  }, [peak, pos.t, map, homes, places, cur, disruptions]);

  // The picked resident's story, for the panel and for their words pinned on the map.
  const resident = useResident(runId, selected, done);
  const quote = resident.detail ? latestQuote(resident.detail, pos.t) : null;
  const callout = useMemo(
    () => (selected !== null && resident.detail ? { agentId: selected, tick: quote?.tick ?? null, quote: quote && plainRefs(quote.text, map) } : null),
    [selected, resident.detail, quote, map],
  );

  // The run plate and Export on the header band.
  const details = usePopover();
  useBandExtra(
    run ? (
      <>
        <a className="onnavy line" href={href({ name: 'runs' })}>
          <Icon name="back" small />
          All runs
        </a>
        <div className="platewrap">
          <button
            ref={details.button}
            type="button"
            className="runplate"
            aria-expanded={details.open}
            aria-haspopup="dialog"
            onClick={() => details.setOpen(!details.open)}
            title="Run details"
          >
            <b>{runLabel(run)}</b>
          </button>
          {details.open && (
            <div ref={details.box} className="popover rundetails" role="dialog" aria-label="Run details">
              <RunDetails run={run} stats={stats} map={map} onRenamed={setRun} />
            </div>
          )}
        </div>
        <Menu className="onbar" label="More run actions" summary={<>More <Icon name="down" small /></>}>
          <button type="button" data-close onClick={() => details.setOpen(true)}>
            Run details
          </button>
          {run.status === 'complete' && <a href={href({ name: 'report', id: run.run_id })}>Run report</a>}
          {run.ticks_done > 0 && run.status !== 'running' && run.status !== 'pending' && (
            <a href={exportUrl(run.run_id)} download>
              Export data
            </a>
          )}
        </Menu>
      </>
    ) : null,
    [run, stats, details.open],
  );

  const onBack = useCallback(() => jump(posRef.current.t - 1), [jump]);
  const onForward = useCallback(() => jump(posRef.current.t + 1), [jump]);
  const onCatchUp = useCallback(() => setHeldTick(posRef.current.t), []);

  if (error)
    return (
      <div className="page">
        <div className="state">
          <h2>This run can’t be shown</h2>
          <p>{error}</p>
          <a className="btn" href={href({ name: 'runs' })}>
            <Icon name="back" small />
            Back to runs
          </a>
        </div>
      </div>
    );
  if (!run || !map)
    return (
      <div className="stage" aria-busy="true">
        <p className="sr" role="status">
          Loading the run…
        </p>
      </div>
    );
  if (done === 0 && isLive)
    return (
      <div className="page">
        <div className="state" role="status">
          <h2>{run.status === 'pending' ? 'Waiting to start' : stopping ? 'Stopping…' : 'Working on the first quarter-day'}</h2>
          <span className="progress wait" aria-hidden="true">
            <i style={{ ['--p' as string]: '100%' }} />
          </span>
          <p>The map opens here as soon as the first quarter-day is done.</p>
          {!stopping && (
            <button type="button" className="btn" onClick={() => void stop()}>
              <svg className="i-fill" aria-hidden="true"><use href="#i-stop" /></svg>
              Stop run
            </button>
          )}
        </div>
      </div>
    );
  if (done === 0)
    return (
      <div className="page">
        <div className="state">
          <h2>Nothing to show yet</h2>
          <p>
            {run.status === 'failed'
              ? `This run failed before its first quarter-day. ${run.failure_reason ? plainError(run.failure_reason) : ''}`
              : 'This run has not finished a quarter-day yet.'}
          </p>
          <a className="btn" href={href({ name: 'runs' })}>
            <Icon name="back" small />
            Back to runs
          </a>
        </div>
      </div>
    );

  const value = index[pos.t];
  let left = '';
  const r = rate.current;
  if (isLive && r && r.d1 > r.d0 && r.t1 > r.t0) left = `${durationText((((nTicks - done) * (r.t1 - r.t0)) / (r.d1 - r.d0)) / 1000)} left`;
  const liveRow = !isLive ? null : confirmStop ? (
    <div className="statusrow live">
      <InlineConfirm
        message="Stop the run here? The quarter-days done so far are kept."
        yes="Stop run"
        no="Keep running"
        onYes={() => void stop()}
        onNo={() => setConfirmStop(false)}
      />
    </div>
  ) : (
    <div className="statusrow live">
      <span className={stopping ? 'pill' : 'pill now'}>{stopping ? 'Stopping…' : run.status === 'pending' ? 'Waiting' : 'Running'}</span>
      <span className="txt">
        {stopping
          ? `Stops after quarter-day ${done + 1}. Nothing after it is charged.`
          : <>
              <span>Quarter-day {done} of {nTicks} done</span>
              {left && <span>{left}</span>}
            </>}
      </span>
      {!stopping && <Progress done={done} total={nTicks} small />}
      {pos.t < done - 1 && (
        <button type="button" className="lnk" onClick={() => jump(done - 1)}>
          Follow live
        </button>
      )}
      {!stopping && (
        <button type="button" className="stop" onClick={() => setConfirmStop(true)}>
          <svg className="i-fill" aria-hidden="true"><use href="#i-stop" /></svg>
          Stop run
        </button>
      )}
    </div>
  );
  const finishedRow =
    wasLive && run.status === 'complete' && !run.invalid ? (
      <div className="statusrow">
        <span className="pill done">Complete</span>
        <span className="txt">All {nTicks} quarter-days done.</span>
      </div>
    ) : null;
  const notice =
    run.status === 'stopped'
      ? { pill: 'Stopped', text: `Stopped after ${done} of ${nTicks} quarter-days. Can be replayed, can’t be compared.` }
      : run.status === 'failed'
        ? { pill: 'Failed', text: run.failure_reason ? plainError(run.failure_reason) : `Failed after ${done} of ${nTicks} quarter-days.` }
        : run.invalid
          ? { pill: 'Invalid', text: 'More than 2% of AI replies were lost, so this run can’t be compared.' }
          : null;

  return (
    <div className="stage viewer">
      <section className="statcol" aria-label="The town now">
        <div className="ix">
          <span className="lab" title="How upset the whole town is right now, 0 to 10. Higher is worse.">
            Disruption index
          </span>
          <span className="big num">
            <b className="reading">{value === undefined ? '–' : indexText(value)}</b>
            <small>of 10</small>
          </span>
          {noIndex && (
            <p className="err" role="alert">
              <Icon name="alert" small />
              <span>
                <ErrText what="Couldn’t load the index, so the worst moment is unknown." fix="Check the simulator is running, then reload." />
              </span>
            </p>
          )}
        </div>
        <dl className="counts">
          <div>
            <dt>Upset residents</dt>
            <dd className="num">
              <b className="num">{cur ? counts.upset : '–'}</b> of <span className="num">{counts.total}</span>
            </dd>
          </div>
        </dl>
        <div className="when">
          <b className="num">Day {dayOf(pos.t)}</b>
          <span>{phaseOf(pos.t)}</span>
        </div>
      </section>
      <div className="mapcell">
        <MapStage
          map={map}
          disruptions={disruptions}
          tick={pos.t}
          step={pos.s}
          frame={cur?.frame ?? null}
          agents={cur?.agents ?? null}
          homes={homes}
          selected={selected}
          worst={worst}
          callout={callout}
          insets={INSETS}
          numbered={disruptions.length > 1}
          onPick={pick}
          heat={heat ? (heat.total ?? 'loading') : null}
          label={`Map of the town, ${tickLabel(pos.t).toLowerCase()}: ${counts.moving} residents on the move, ${counts.upset} upset.`}
        />
        <div className="mapfoot">
          <span className="num">On the move {cur ? counts.moving : '–'}</span>
          {(run.config.n_traffic ?? 0) > 0 && <span className="num" title="Grey dots, no AI">Traffic {run.config.n_traffic}</span>}
          <button type="button" className="heatbtn" aria-pressed={heatView} onClick={() => setHeatView((v) => !v)}>
            Heat
          </button>
          {heat?.loading && <span role="status">Adding up the days…</span>}
          <Menu className="up key" label="Map key" summary={<>Map key <Icon name="down" small /></>}>
            {heatView ? <HeatKey /> : <UpsetKeys />}
          </Menu>
        </div>
      </div>

      <TimeBar
        nTicks={nTicks}
        done={done}
        tick={pos.t}
        step={pos.s}
        playing={playing}
        speed={speed}
        index={index}
        peak={isLive ? null : peak}
        disruptions={disruptions}
        map={map}
        notRun={run.status === 'stopped' ? 'Not run: stopped' : run.status === 'failed' ? 'Not run: the run failed' : 'Not run yet'}
        statusRow={
          liveRow ??
          (notice ? (
            <div className="statusrow">
              <span className={notice.pill === 'Failed' ? 'pill failed' : 'pill'}>{notice.pill}</span>
              <span className="txt">{notice.text}</span>
              <a className="lnk" href={href({ name: 'new', from: run.run_id })}>
                Reuse these settings
              </a>
            </div>
          ) : (
            finishedRow
          ))
        }
        onPlay={togglePlay}
        onBack={onBack}
        onForward={onForward}
        onSpeed={setSpeed}
        onSeek={seek}
        onJump={jump}
        menuExtra={
          run.status === 'complete' && !run.invalid ? (
            <>
              <a href={href({ name: 'compare', runs: [run.run_id] })}>Compare with another run</a>
              <a href={href({ name: 'new', from: run.run_id })}>Reuse these settings</a>
            </>
          ) : null
        }
      />

      <div className="sidecol">
        <div className="sidetabs" role="tablist" aria-label="Side panel">
          {(['residents', 'disruptions'] as const).map((k) => (
            <button key={k} type="button" role="tab" aria-selected={side === k} onClick={() => setSide(k)}>
              {k === 'residents' ? 'Residents' : 'Disruptions'}
            </button>
          ))}
        </div>
        <div className="sidepane" role="tabpanel" hidden={side !== 'disruptions'}>
          <DisruptionList map={map} disruptions={disruptions} tick={pos.t} done={done} onJump={jump} />
        </div>
        <div className="sidepane" role="tabpanel" hidden={side !== 'residents'}>
        <ResidentsPanel
          map={map}
          disruptions={disruptions}
          nTicks={nTicks}
          done={done}
          tick={panelTick}
          nowTick={pos.t}
          decisions={panelData?.decisions ?? null}
          hasDecisions={run.decider !== 'none'}
          burdenNow={burdenNow}
          residentIds={ids}
          selected={selected}
          detail={resident.detail}
          detailError={resident.error}
          where={where}
          onSelect={select}
          onSeek={jump}
          onCatchUp={onCatchUp}
          onHold={setHolding}
          focusKey={focusKey}
        />
        </div>
      </div>

      <p className="sr" aria-live="polite">
        {announce}
      </p>
    </div>
  );
}
