import { memo, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { daysOf, isNight, tickLabel, type CityMap, type ConfigDisruption } from '../api';
import { dayMarks, linePoints } from '../lib/chart';
import { token } from '../lib/colour';
import { disruptionTitle } from '../lib/names';
import { useSize } from '../lib/useSize';
import { Icon, SignIcon } from '../ui/Icons';
import { Menu } from '../ui/Menu';
import { indexText } from '../lib/words';

export const SPEEDS = [
  { value: 4, label: '1x' },
  { value: 8, label: '2x' },
  { value: 16, label: '4x' },
  { value: 32, label: '8x' },
];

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
  /** For naming the disruptions by their street or place. */
  map: CityMap | null;
  /** The label on the part that was never run: "Not run yet", or why it never will be. */
  notRun: string;
  statusRow?: ReactNode;
  /** Extra links for the time bar's menu (compare, reuse). */
  menuExtra?: ReactNode;
  onPlay: () => void;
  onBack: () => void;
  onForward: () => void;
  onSpeed: (v: number) => void;
  /** Seek to a tick and step (from the timeline). */
  onSeek: (tick: number, step: number) => void;
  /** Jump to a moment (the worst-moment chip, keys). */
  onJump: (tick: number) => void;
}

const X0 = 30;
const PAD_R = 6;
const TOP = 8;
const LINE_H = 34;

/** The time bar: play, step and speed, the worst-moment chip, and the index over the run as a keyboard slider. */
function TimeBar(p: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const { w } = useSize(() => wrap.current, 700);
  const [hover, setHover] = useState<{ x: number; y: number; t: number } | null>(null);

  const span = Math.max(0, w - X0 - PAD_R); // the box can measure 0 wide mid-layout
  const cx = (t: number) => X0 + (t / p.nTicks) * span;
  const max = useMemo(() => {
    const top = Math.max(0, ...p.index);
    return top <= 4.2 ? 5 : Math.min(10, Math.ceil(top + 0.8));
  }, [p.index]);
  const y = (v: number) => TOP + LINE_H - (v / max) * LINE_H;
  const rows = p.disruptions.length;
  const h = TOP + LINE_H + 8 + rows * 14 + 4;

  // The static parts of the chart only change with the data and the width.
  const chart = useMemo(() => {
    const ink = token('--ink');
    const nights: ReactNode[] = [];
    for (let t = 3; t < p.nTicks; t += 4) {
      nights.push(<rect key={t} x={cx(t)} y={TOP} width={cx(1) - cx(0)} height={LINE_H} fill={ink} opacity={0.045} />);
    }
    const pts = linePoints(p.index, cx, y);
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
            <rect width="6" height="6" fill={token('--color-paper-3')} />
            <rect width="2" height="6" fill={ink} opacity=".08" />
          </pattern>
        </defs>
        {nights}
        {[0, max / 2, max].map((v) => (
          <g key={v}>
            <line x1={X0} x2={w - PAD_R} y1={y(v)} y2={y(v)} stroke={ink} strokeOpacity={0.12} />
            <text x={X0 - 6} y={y(v) + 3.5} textAnchor="end" className="axis">
              {v}
            </text>
          </g>
        ))}
        {p.index.length > 0 && (
          <>
            <polygon points={`${cx(0)},${y(0)} ${pts} ${cx(p.index.length)},${y(0)}`} fill={token('--instrument')} opacity={0.14} />
            <polyline points={pts} fill="none" stroke={token('--instrument')} strokeWidth={1.6} strokeLinejoin="round" />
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
          <circle cx={cx(p.peak + 0.5)} cy={y(p.index[p.peak] ?? 0)} r={4.5} fill={token('--color-paper-3')} stroke={token('--instrument')} strokeWidth={2} />
        )}
        {p.disruptions.map((d, k) => {
          const yy = TOP + LINE_H + 7 + k * 14;
          const x1 = cx(d.start_tick);
          const x2 = cx(Math.min(p.nTicks, d.start_tick + d.duration));
          const title = disruptionTitle(p.map, d);
          return (
            <g key={k}>
              <rect x={x1} y={yy} width={Math.max(2, x2 - x1)} height={8} fill={fill[d.kind]} stroke={ink} strokeWidth={1} />
              {/* about 6.8 px a letter at 12 px */}
              {x2 + 12 + title.length * 6.8 < w && (
                <text x={x2 + 6} y={yy + 8.5} className="strip-label">
                  {title}
                </text>
              )}
            </g>
          );
        })}
      </>
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.index, p.nTicks, p.done, p.notRun, p.peak, p.disruptions, p.map, w, max]);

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

  return (
    <section className="timebar" aria-label="Playback">
      <div className="controls">
        <button type="button" className="play" aria-label={p.playing ? 'Pause' : 'Play'} onClick={p.onPlay}>
          <svg aria-hidden="true">
            <use href={p.playing ? '#i-pause' : '#i-play'} />
          </svg>
        </button>
        <Menu className="up" label="Playback options" summary={<span aria-hidden="true">…</span>}>
          <div className="steps">
            <button type="button" className="stepbtn" aria-label="Back a quarter-day" onClick={p.onBack}>
              <Icon name="back" />
            </button>
            <button type="button" className="stepbtn" aria-label="Forward a quarter-day" onClick={p.onForward}>
              <Icon name="fwd" />
            </button>
          </div>
          <div className="seg mono speed" role="group" aria-label="Speed">
            {SPEEDS.map((s) => (
              <button key={s.value} type="button" aria-pressed={p.speed === s.value} onClick={() => p.onSpeed(s.value)}>
                {s.label}
              </button>
            ))}
          </div>
          {p.menuExtra}
        </Menu>
      </div>
      <div className="track">
        {p.statusRow}
        <div className="jumps">
          {p.peak !== null && (
            <button
              type="button"
              className="jump worst"
              aria-label={`Jump to the worst moment, ${tickLabel(p.peak).toLowerCase()}, index ${indexText(p.index[p.peak] ?? 0)} of 10`}
              onClick={() => p.onJump(p.peak!)}
            >
              <SignIcon name="worst" />
              <span>Worst moment</span>
              <span>{tickLabel(p.peak).replace('Day', 'day')}</span>
            </button>
          )}
          <span className="readout">
            <span>{tickLabel(p.tick)}</span>
            {isNight(p.tick) && <span> everyone is home</span>}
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
          aria-valuetext={`${tickLabel(p.tick)}, disruption index ${indexText(value ?? 0)} of 10`}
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
              <line x1={0} x2={0} y1={0} y2={h} stroke={token('--action')} strokeWidth={2} />
              <rect x={-17} y={0} width={34} height={18} fill={token('--action')} />
              <text x={0} y={13} textAnchor="middle" className="tab">
                {value === undefined ? '–' : indexText(value)}
              </text>
            </g>
          </svg>
          <div className="days" aria-hidden="true">
            {dayMarks(Math.ceil(daysOf(p.nTicks)), (span * 4) / p.nTicks, Math.ceil(daysOf(p.nTicks)) >= 100 ? 64 : 52, false)
              // "Day 1" is left-aligned and the rest are centred, so the label after it needs more room.
              .filter((d, i, all) => i === 0 || (cx((d - 1) * 4) - cx((all[i - 1] - 1) * 4) > (all[i - 1] === 1 ? 66 : 44)))
              .map((d) => (
                // near the right edge a label ends at its mark instead of centring on it, so the last day stays
                <span key={d} style={{ left: cx((d - 1) * 4) }} className={d === 1 ? 'first' : cx((d - 1) * 4) > w - 28 ? 'last' : undefined}>
                  Day {d}
                </span>
              ))}
          </div>
        </div>
      </div>
      {hover && hover.t < p.done && (
        <div className="tip" style={{ left: hover.x + 12, top: hover.y - 52 }}>
          {tickLabel(hover.t)}
          <span>index {indexText(p.index[hover.t] ?? 0)} of 10</span>
        </div>
      )}
    </section>
  );
}

export default memo(TimeBar);
