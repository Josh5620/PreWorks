import { memo, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { KIND_LABELS, dayOf, isNight, tickLabel, type ConfigDisruption } from '../api';
import { magentaRamp, token } from '../lib/colour';
import { Icon, SignIcon, type SignName } from '../ui/Icons';

export const SPEEDS = [
  { value: 4, label: '1x' },
  { value: 8, label: '2x' },
  { value: 16, label: '4x' },
  { value: 32, label: '8x' },
];
const SIGN: Record<ConfigDisruption['kind'], SignName> = { roadblock: 'rb', road_closure: 'cl', construction: 'cn' };

interface Props {
  nTicks: number;
  /** Ticks written so far (all of them for a finished run). */
  done: number;
  tick: number;
  step: number;
  playing: boolean;
  speed: number;
  /** Index value per tick, for the ticks written. */
  index: number[];
  peak: number | null;
  disruptions: ConfigDisruption[];
  /** The label on the part that was never run: "Not run yet", or why it never will be. */
  notRun: string;
  statusRow?: ReactNode;
  onPlay: () => void;
  onBack: () => void;
  onForward: () => void;
  onSpeed: (v: number) => void;
  /** Seek to a tick and step (from the timeline). */
  onSeek: (tick: number, step: number) => void;
  /** Jump to a moment (chips, keys): lands mid-quarter-day so people are out. */
  onJump: (tick: number) => void;
}

/** Day 1, then every 1, 2, 5, 10 or 20 days (whichever leaves room for the labels), at their true positions. */
function dayMarks(lastDay: number, pxPerDay: number): number[] {
  const every = [1, 2, 5, 10, 20, 50].find((n) => n * pxPerDay >= (lastDay >= 100 ? 64 : 52)) ?? 100;
  const out = [1];
  for (let d = every; d <= lastDay; d += every) out.push(d);
  return out;
}

const X0 = 30;
const PAD_R = 6;
const TOP = 8;
const LINE_H = 46;

/** The time bar: play, step and speed, jump chips, and the index over the run as a keyboard slider. */
function TimeBar(p: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(700);
  const [hover, setHover] = useState<{ x: number; y: number; t: number } | null>(null);
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(el.clientWidth || 700));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const span = w - X0 - PAD_R;
  const cx = (t: number) => X0 + (t / p.nTicks) * span;
  const max = useMemo(() => {
    const top = Math.max(0, ...p.index);
    return top <= 42 ? 50 : Math.min(100, Math.ceil((top + 8) / 10) * 10);
  }, [p.index]);
  const y = (v: number) => TOP + LINE_H - (v / max) * LINE_H;
  const rows = p.disruptions.length;
  const h = TOP + LINE_H + 8 + rows * 11 + 4;

  // The static parts of the chart only change with the data and the width.
  const chart = useMemo(() => {
    const ramp = magentaRamp();
    const navy = token('--navy');
    const ink = token('--ink');
    const nights: ReactNode[] = [];
    for (let t = 3; t < p.nTicks; t += 4) {
      nights.push(<rect key={t} x={cx(t)} y={TOP} width={cx(1) - cx(0)} height={LINE_H} fill={navy} opacity={0.045} />);
    }
    const pts = p.index.map((v, t) => `${cx(t + 0.5).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
    const fill = { roadblock: 'url(#ch-rb)', road_closure: 'url(#ch-cl)', construction: 'url(#ch-cn)' } as const;
    return (
      <>
        <defs>
          <pattern id="ch-cn" width="12" height="9" patternUnits="userSpaceOnUse">
            <rect width="12" height="9" fill={token('--orange')} />
            <path d="M0 0L6 4.5L0 9M6 0L12 4.5L6 9" stroke={ink} strokeWidth="1.4" fill="none" />
          </pattern>
          <pattern id="ch-cl" width="12" height="9" patternUnits="userSpaceOnUse">
            <rect width="12" height="9" fill={token('--yellow')} />
            <path d="M0 0L6 4.5L0 9M6 0L12 4.5L6 9" stroke={ink} strokeWidth="1.1" fill="none" />
          </pattern>
          <pattern id="ch-rb" width="10" height="9" patternUnits="userSpaceOnUse" patternTransform="skewX(-30)">
            <rect width="10" height="9" fill="#fff" />
            <rect width="5" height="9" fill={token('--red')} />
          </pattern>
          <pattern id="ch-notyet" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="#fff" />
            <rect width="2" height="6" fill={navy} opacity=".08" />
          </pattern>
        </defs>
        {nights}
        {[0, max / 2, max].map((v) => (
          <g key={v}>
            <line x1={X0} x2={w - PAD_R} y1={y(v)} y2={y(v)} stroke={navy} strokeOpacity={0.12} />
            <text x={X0 - 6} y={y(v) + 3.5} textAnchor="end" className="axis">
              {v}
            </text>
          </g>
        ))}
        {p.index.length > 0 && (
          <>
            <polygon points={`${cx(0)},${y(0)} ${pts} ${cx(p.index.length)},${y(0)}`} fill={ramp[3]} opacity={0.16} />
            <polyline points={pts} fill="none" stroke={ink} strokeWidth={1.6} strokeLinejoin="round" />
          </>
        )}
        {p.done < p.nTicks && (
          <>
            <rect x={cx(p.done)} y={TOP} width={cx(p.nTicks) - cx(p.done)} height={LINE_H} fill="url(#ch-notyet)" />
            <text x={cx(p.done) + 8} y={TOP + 14} className="axis" textAnchor="start">
              {p.notRun}
            </text>
          </>
        )}
        {p.peak !== null && (
          <circle cx={cx(p.peak + 0.5)} cy={y(p.index[p.peak] ?? 0)} r={4.5} fill="#fff" stroke={navy} strokeWidth={2} />
        )}
        {p.disruptions.map((d, k) => {
          const yy = TOP + LINE_H + 7 + k * 11;
          const x1 = cx(d.start_tick);
          const x2 = cx(Math.min(p.nTicks, d.start_tick + d.duration));
          return (
            <g key={k}>
              <rect x={x1} y={yy} width={Math.max(2, x2 - x1)} height={8} rx={2} fill={fill[d.kind]} stroke={ink} strokeWidth={1} />
              {x2 + 90 < w && (
                <text x={x2 + 6} y={yy + 7.5} className="strip-label">
                  {KIND_LABELS[d.kind]}
                </text>
              )}
            </g>
          );
        })}
      </>
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.index, p.nTicks, p.done, p.notRun, p.peak, p.disruptions, w, max]);

  const frac = Math.min(p.step, 59.999) / 60;
  const playX = cx(p.tick + (isNight(p.tick) ? 0 : frac));
  const value = p.index[p.tick];
  const toTick = (clientX: number): { t: number; s: number } => {
    const b = wrap.current!.getBoundingClientRect();
    const px = ((clientX - b.left) / b.width) * w;
    const f = Math.max(0, Math.min(p.done - 0.0001, ((px - X0) / span) * p.nTicks));
    return { t: Math.floor(f), s: (f % 1) * 60 };
  };
  const onKey = (e: KeyboardEvent) => {
    const k = e.key;
    const by = e.shiftKey ? 4 : 1;
    let t: number | null = null;
    if (k === 'ArrowLeft' || k === 'ArrowDown') t = p.tick - by;
    else if (k === 'ArrowRight' || k === 'ArrowUp') t = p.tick + by;
    else if (k === 'PageDown') t = p.tick - 4;
    else if (k === 'PageUp') t = p.tick + 4;
    else if (k === 'Home') t = 0;
    else if (k === 'End') t = p.done - 1;
    if (t === null) return; // Space and 1-4 go on to the page's own keys
    e.preventDefault();
    e.stopPropagation();
    p.onJump(Math.max(0, Math.min(p.done - 1, t)));
  };

  const starts = [...p.disruptions].sort((a, b) => a.start_tick - b.start_tick);
  return (
    <section className="timebar" aria-label="Playback">
      <div className="controls">
        <button type="button" className="stepbtn" aria-label="Back a quarter-day" onClick={p.onBack}>
          <Icon name="back" />
        </button>
        <button type="button" className="play" aria-label={p.playing ? 'Pause' : 'Play'} onClick={p.onPlay}>
          <svg aria-hidden="true">
            <use href={p.playing ? '#i-pause' : '#i-play'} />
          </svg>
        </button>
        <button type="button" className="stepbtn" aria-label="Forward a quarter-day" onClick={p.onForward}>
          <Icon name="fwd" />
        </button>
        <div className="seg mono speed" role="group" aria-label="Speed">
          {SPEEDS.map((s) => (
            <button key={s.value} type="button" aria-pressed={p.speed === s.value} onClick={() => p.onSpeed(s.value)}>
              {s.label}
            </button>
          ))}
        </div>
      </div>
      <div className="track">
        {p.statusRow}
        <div className="jumps">
          <span>Jump to</span>
          {starts.map((d, i) => {
            const ready = d.start_tick < p.done;
            return (
              <button
                key={i}
                type="button"
                className="jump"
                disabled={!ready}
                aria-label={`Jump to when the ${KIND_LABELS[d.kind].toLowerCase()} starts, ${tickLabel(d.start_tick).toLowerCase()}`}
                onClick={() => p.onJump(d.start_tick)}
              >
                <SignIcon name={SIGN[d.kind]} />
                {KIND_LABELS[d.kind]} · day {dayOf(d.start_tick)}
              </button>
            );
          })}
          {p.peak !== null && (
            <button
              type="button"
              className="jump worst"
              aria-label={`Jump to the worst moment, ${tickLabel(p.peak).toLowerCase()}, index ${Math.round(p.index[p.peak] ?? 0)} of 100`}
              onClick={() => p.onJump(p.peak!)}
            >
              <SignIcon name="worst" />
              Worst moment · {tickLabel(p.peak).replace('Day', 'day')}
            </button>
          )}
          <span className="readout mono">
            Quarter-day {p.tick + 1} of {p.nTicks}
            {isNight(p.tick) ? ' · night, everyone is home' : ` · step ${Math.floor(p.step) + 1} of 60`}
          </span>
        </div>
        <div
          ref={wrap}
          className="chartwrap"
          role="slider"
          tabIndex={0}
          aria-label="Timeline of the disruption index"
          aria-valuemin={1}
          aria-valuemax={p.nTicks}
          aria-valuenow={p.tick + 1}
          aria-valuetext={`${tickLabel(p.tick)}, disruption index ${Math.round(value ?? 0)} of 100`}
          onKeyDown={onKey}
          onPointerDown={(e) => {
            (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
            const { t, s } = toTick(e.clientX);
            p.onSeek(t, s);
          }}
          onPointerMove={(e) => {
            const { t, s } = toTick(e.clientX);
            if (e.buttons) p.onSeek(t, s);
            setHover({ x: e.clientX, y: e.clientY, t });
          }}
          onPointerLeave={() => setHover(null)}
        >
          <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden="true">
            {chart}
            <g transform={`translate(${playX},0)`}>
              <line x1={0} x2={0} y1={0} y2={h} stroke={token('--navy')} strokeWidth={2} />
              <rect x={-17} y={0} width={34} height={18} rx={4} fill={token('--navy')} />
              <text x={0} y={13} textAnchor="middle" className="tab">
                {value === undefined ? '–' : Math.round(value)}
              </text>
            </g>
          </svg>
          <div className="days mono" aria-hidden="true">
            {dayMarks(Math.ceil(p.nTicks / 4), (span * 4) / p.nTicks)
              // "Day 1" is left-aligned and the rest are centred, so the label after it needs more room.
              .filter((d, i, all) => i === 0 || (cx((d - 1) * 4) - cx((all[i - 1] - 1) * 4) > (all[i - 1] === 1 ? 66 : 44) && cx((d - 1) * 4) <= w - 28))
              .map((d) => (
                <span key={d} style={{ left: cx((d - 1) * 4) }} className={d === 1 ? 'first' : undefined}>
                  Day {d}
                </span>
              ))}
          </div>
        </div>
      </div>
      {hover && hover.t < p.done && (
        <div className="tip" style={{ left: hover.x + 12, top: hover.y - 52 }}>
          {tickLabel(hover.t)}
          <span>index {Math.round(p.index[hover.t] ?? 0)} of 100</span>
        </div>
      )}
    </section>
  );
}

export default memo(TimeBar);
