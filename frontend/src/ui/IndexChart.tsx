import { useRef } from 'react';
import { daysOf, tickLabel, type RunReport } from '../api';
import { linePoints, niceMax } from '../lib/chart';
import { KIND_COLOUR, token } from '../lib/colour';
import { useSize } from '../lib/useSize';
import { indexText } from '../lib/words';

/** The disruption index over the whole run, with each disruption's days shaded in its kind's colour. */
export default function IndexChart({ values, nTicks, disruptions, height = 150 }: { values: number[]; nTicks: number; disruptions: RunReport['disruptions']; height?: number }) {
  const box = useRef<HTMLDivElement>(null);
  const { w } = useSize(() => box.current, 480);
  const H = height;
  const L = 30;
  const R = 8;
  const TOP = 8;
  const BOTTOM = 22;
  const top = Math.max(0, ...values);
  const max = niceMax(top);
  const x = (t: number) => L + (t / nTicks) * (w - L - R);
  const y = (v: number) => TOP + (1 - v / max) * (H - TOP - BOTTOM);
  const ink = token('--map-ink');
  const days = Math.ceil(daysOf(nTicks));
  const marks = [...new Set([1, Math.round((days + 1) / 2), days])];
  const pts = linePoints(values, x, y);
  const peak = values.indexOf(top);
  return (
    <div className="rchart" ref={box}>
      <svg
        width={w}
        height={H}
        viewBox={`0 0 ${w} ${H}`}
        role="img"
        aria-label={`Disruption index over ${days} days, peaking at ${indexText(top)} of 10 on ${tickLabel(Math.max(0, peak)).toLowerCase()}. Shaded: the days each disruption was up.`}
      >
        {disruptions.map((d) => (
          <rect key={d.disruption_id} x={x(d.start_tick)} y={TOP} width={x(d.end_tick + 1) - x(d.start_tick)} height={H - TOP - BOTTOM} fill={token(KIND_COLOUR[d.kind])} opacity={0.16} />
        ))}
        {[0, max / 2, max].map((v) => (
          <g key={v}>
            <line x1={L} x2={w - R} y1={y(v)} y2={y(v)} stroke={ink} strokeOpacity={0.12} />
            <text x={L - 6} y={y(v) + 3.5} textAnchor="end" className="axis">
              {v}
            </text>
          </g>
        ))}
        {marks.map((d, i) => {
          const last = i === marks.length - 1 && d > 1;
          return (
            <text key={d} x={last ? x(nTicks) : x((d - 1) * 4)} y={H - 6} textAnchor={i === 0 ? 'start' : last ? 'end' : 'middle'} className="axis">
              Day {d}
            </text>
          );
        })}
        {values.length > 0 && (
          <>
            <polyline className="trace" points={pts} fill="none" stroke={ink} strokeWidth={1.6} strokeLinejoin="round" />
            <circle cx={x(peak + 0.5)} cy={y(top)} r={4} fill={token('--color-sheet')} stroke={ink} strokeWidth={2} />
          </>
        )}
      </svg>
    </div>
  );
}
