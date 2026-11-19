import { useEffect, useMemo, useRef, useState } from 'react';
import { describeRun, runLabel, tickLabel, type CompareRun, type ConfigDisruption, type RunStatusResponse } from '../api';
import { RUN_SLOTS, token } from '../lib/colour';

const H = 300;
const L = 34;
const GUTTER = 190;
const TOP = 14;
const BOTTOM = 36;
const GAP = 30;

/** The index of each run as one value per quarter-day. */
export function valuesOf(c: CompareRun): number[] {
  const out: number[] = [];
  for (const [t, v] of c.index.all) out[t] = v;
  return out;
}

/** Day labels that leave room for each other: every 1, 2, 5, 10 or 20 days. */
function dayMarks(lastDay: number, pxPerDay: number): number[] {
  const every = [1, 2, 5, 10, 20, 50].find((n) => n * pxPerDay >= 52) ?? 100;
  const out = [1];
  for (let d = every; d <= lastDay; d += every) if (d > 1 && (d - 1) * pxPerDay >= 52) out.push(d);
  return out;
}

/** The disruption index of 2 to 4 runs over time, each in its own colour and line style, labelled at its end. */
export default function CompareChart({ runs, shaded }: { runs: CompareRun[]; shaded: ConfigDisruption[] | null }) {
  const wrap = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(800);
  const [hover, setHover] = useState<{ t: number; x: number; y: number } | null>(null);
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(el.clientWidth || 800));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const series = useMemo(() => runs.map(valuesOf), [runs]);
  const T = Math.max(...runs.map((c) => c.run.n_ticks));
  const top = Math.max(0, ...series.flat());
  const max = Math.max(50, Math.ceil((top + 6) / 10) * 10);
  const x = (t: number) => L + (t / T) * (w - L - GUTTER);
  const y = (v: number) => TOP + (1 - v / max) * (H - TOP - BOTTOM);
  const colours = RUN_SLOTS.map((s) => token(s.colour));
  const ink = token('--ink');
  const ink2 = token('--ink-2');

  // Labels at the line ends, nudged at least GAP apart and kept inside the chart.
  const ends = series
    .map((s, i) => ({ i, y: y(s[s.length - 1] ?? 0) }))
    .sort((a, b) => a.y - b.y);
  for (let k = 1; k < ends.length; k++) if (ends[k].y - ends[k - 1].y < GAP) ends[k].y = ends[k - 1].y + GAP;
  const over = ends.length ? ends[ends.length - 1].y - (H - BOTTOM - 14) : 0;
  if (over > 0) ends.forEach((e) => (e.y -= over));
  ends.forEach((e, k) => (e.y = Math.max(e.y, TOP + 10 + k * GAP)));

  const shadeColour = (d: ConfigDisruption) => token(d.kind === 'construction' ? '--orange' : d.kind === 'road_closure' ? '--yellow' : '--red');
  const avg = (c: CompareRun) => c.summary.all.mean;
  // An unnamed run is called after its setup, so the legend keeps only the parts that differ between runs.
  const parts = runs.map((c) => (c.run.name ? null : describeRun(c.run as RunStatusResponse).split(', ')));
  const differs = (k: number) => new Set(parts.map((p) => p?.[k])).size > 1;
  const name = (r: RunStatusResponse) => {
    const p = parts[runs.findIndex((c) => c.run.run_id === r.run_id)];
    const keep = p?.filter((_, k) => differs(k));
    return keep?.length ? keep.join(', ') : runLabel(r);
  };

  return (
    <div
      ref={wrap}
      className="cchart"
      onPointerMove={(e) => {
        const b = e.currentTarget.getBoundingClientRect();
        const px = e.clientX - b.left;
        if (px < L || px > w - GUTTER) return setHover(null);
        setHover({ t: Math.max(0, Math.min(T - 1, Math.floor(((px - L) / (w - L - GUTTER)) * T))), x: e.clientX, y: e.clientY });
      }}
      onPointerLeave={() => setHover(null)}
    >
      <svg
        width={w}
        height={H}
        viewBox={`0 0 ${w} ${H}`}
        role="img"
        aria-label={`Disruption index over the run: ${runs.map((c) => `${name(c.run as RunStatusResponse)}, averaging ${avg(c).toFixed(1)}`).join('; ')}.`}
      >
        {shaded?.map((d, k) => (
          <rect key={k} x={x(d.start_tick)} y={TOP} width={x(d.start_tick + d.duration) - x(d.start_tick)} height={H - TOP - BOTTOM} fill={shadeColour(d)} opacity={0.08} />
        ))}
        {[0, 1, 2, 3, 4, 5].map((k) => {
          const v = (max / 5) * k;
          return (
            <g key={k}>
              <line x1={L} x2={w - GUTTER} y1={y(v)} y2={y(v)} stroke={ink} strokeOpacity={0.1} />
              <text x={L - 6} y={y(v) + 3.5} textAnchor="end" className="axis">
                {v}
              </text>
            </g>
          );
        })}
        {dayMarks(Math.ceil(T / 4), ((w - L - GUTTER) * 4) / T).map((d) => (
          <text key={d} x={x((d - 1) * 4)} y={H - 14} textAnchor={d === 1 ? 'start' : 'middle'} className="axis">
            Day {d}
          </text>
        ))}
        {series.map((s, i) => (
          <polyline
            key={runs[i].run.run_id}
            points={s.map((v, t) => `${x(t + 0.5).toFixed(1)},${y(v).toFixed(1)}`).join(' ')}
            fill="none"
            stroke={colours[i]}
            strokeWidth={2.4}
            strokeDasharray={RUN_SLOTS[i].dash || undefined}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        ))}
        {ends.map((e) => {
          const s = series[e.i];
          const label = name(runs[e.i].run as RunStatusResponse);
          return (
            <g key={e.i}>
              <line x1={x(s.length - 0.5)} y1={y(s[s.length - 1] ?? 0)} x2={w - GUTTER + 10} y2={e.y} stroke={colours[e.i]} strokeOpacity={0.5} />
              <text x={w - GUTTER + 14} y={e.y - 2} className="endname" fill={colours[e.i]}>
                {label.length > 24 ? `${label.slice(0, 23)}…` : label}
              </text>
              <text x={w - GUTTER + 14} y={e.y + 12} className="endavg" fill={ink2}>
                average {avg(runs[e.i]).toFixed(1)}
              </text>
            </g>
          );
        })}
        {hover && <line x1={x(hover.t + 0.5)} x2={x(hover.t + 0.5)} y1={TOP} y2={H - BOTTOM} stroke={ink} strokeWidth={1.2} />}
      </svg>
      {hover && (
        <div className="tip" style={{ left: Math.min(window.innerWidth - 320, hover.x + 14), top: hover.y - 20 }}>
          {tickLabel(hover.t)}
          {runs.map((c, i) => (
            <span key={c.run.run_id}>
              <i className="swatch" style={{ background: colours[i] }} />
              {name(c.run as RunStatusResponse)}: {series[i][hover.t] === undefined ? 'not run' : Math.round(series[i][hover.t])}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
