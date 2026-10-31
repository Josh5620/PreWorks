import { useMemo, useState, type MouseEvent } from 'react';
import { tickLabel } from '../api';

export interface ChartWindow {
  start: number;
  /** Exclusive. */
  end: number;
}

export interface ChartLine {
  key: string;
  label: string;
  /** One of the `series-*` classes in styles.css. */
  className: string;
  points: [number, number][];
}

interface Props {
  lines: ChartLine[];
  nTicks: number;
  windows?: ChartWindow[];
  /** Draws the viewer's position when given. */
  tick?: number;
  onSeek?: (tick: number) => void;
  /** A shared top of scale, so charts side by side read the same; else from the lines. */
  max?: number;
  label: string;
}

const W = 640;
const H = 240;
const PAD = { left: 36, right: 12, top: 12, bottom: 28 };
const PLOT_W = W - PAD.left - PAD.right;
const PLOT_H = H - PAD.top - PAD.bottom;

export function niceMax(value: number): number {
  if (value <= 10) return 10;
  return Math.min(100, Math.ceil(value / 10) * 10);
}

/** Lines over ticks, with a hover readout. Higher is worse wherever this is used. */
export default function LineChart({ lines, nTicks, windows = [], tick, onSeek, max, label }: Props) {
  const [hover, setHover] = useState<number | null>(null);
  const lastTick = Math.max(1, nTicks - 1);

  const yMax = useMemo(() => {
    if (max !== undefined) return max;
    let top = 0;
    for (const line of lines) for (const [, v] of line.points) top = Math.max(top, v);
    return niceMax(top);
  }, [lines, max]);

  const x = (t: number) => PAD.left + (t / lastTick) * PLOT_W;
  const y = (v: number) => PAD.top + PLOT_H - (Math.min(v, yMax) / yMax) * PLOT_H;

  const path = (points: [number, number][]) =>
    points.map(([t, v], i) => `${i === 0 ? 'M' : 'L'}${x(t).toFixed(1)},${y(v).toFixed(1)}`).join('');

  const yTicks = [0, yMax / 2, yMax];
  const xStep = Math.max(4, Math.ceil(lastTick / 8 / 4) * 4);
  const xTicks: number[] = [];
  for (let t = 0; t <= lastTick; t += xStep) xTicks.push(t);

  function tickAt(event: MouseEvent<SVGRectElement>): number {
    const rect = event.currentTarget.getBoundingClientRect();
    const frac = (event.clientX - rect.left) / rect.width;
    return Math.max(0, Math.min(lastTick, Math.round(frac * lastTick)));
  }

  const valueAt = (line: ChartLine, t: number) => line.points.find(([pt]) => pt === t)?.[1];
  const hoverX = hover === null ? 0 : x(hover);
  const tipLeft = hover !== null && hoverX > W / 2;

  return (
    <div className="chart-box">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
        {windows.map((w, i) => {
          const x0 = x(Math.max(0, w.start));
          const x1 = x(Math.min(lastTick, w.end - 1));
          return x1 >= x0 ? (
            <rect key={i} className="window" x={x0} y={PAD.top} width={Math.max(2, x1 - x0)} height={PLOT_H} />
          ) : null;
        })}
        {yTicks.map((v) => (
          <g key={v}>
            <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
            <text className="axis" x={PAD.left - 6} y={y(v) + 4} textAnchor="end">
              {v}
            </text>
          </g>
        ))}
        {xTicks.map((t) => (
          <text key={t} className="axis" x={x(t)} y={H - 8} textAnchor="middle">
            {t}
          </text>
        ))}
        {lines.map((line) => (
          <path key={line.key} className={`series ${line.className}`} d={path(line.points)} />
        ))}
        {tick !== undefined && <line className="cursor" x1={x(tick)} x2={x(tick)} y1={PAD.top} y2={PAD.top + PLOT_H} />}
        {hover !== null && <line className="crosshair" x1={hoverX} x2={hoverX} y1={PAD.top} y2={PAD.top + PLOT_H} />}
        <rect
          className="hit"
          x={PAD.left}
          y={PAD.top}
          width={PLOT_W}
          height={PLOT_H}
          style={onSeek ? undefined : { cursor: 'default' }}
          onMouseMove={(e) => setHover(tickAt(e))}
          onMouseLeave={() => setHover(null)}
          onClick={(e) => onSeek?.(tickAt(e))}
        />
      </svg>
      {hover !== null && (
        <div
          className="tooltip"
          style={tipLeft ? { right: `${(1 - hoverX / W) * 100 + 1}%` } : { left: `${(hoverX / W) * 100 + 1}%` }}
        >
          <div className="tooltip-title">
            Tick {hover} ({tickLabel(hover)})
          </div>
          {lines.map((line) => {
            const v = valueAt(line, hover);
            return (
              <div key={line.key} className="tooltip-row">
                <span className={`swatch line ${line.className}`} />
                <span>{line.label}</span>
                <span className="num">{v === undefined ? 'None' : v.toFixed(1)}</span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
