import type { IndexSeries } from '../api';
import LineChart, { type ChartWindow } from './LineChart';

export type { ChartWindow };

interface Props {
  series: IndexSeries;
  nTicks: number;
  tick: number;
  windows: ChartWindow[];
  onSeek?: (tick: number) => void;
}

const SERIES: { key: keyof IndexSeries; label: string; className: string }[] = [
  { key: 'all', label: 'Whole town', className: 'series-all' },
  { key: 'inner', label: 'Inner city', className: 'series-1' },
  { key: 'established', label: 'Established suburbs', className: 'series-2' },
  { key: 'outer', label: 'Outer suburbs', className: 'series-3' },
];

export default function IndexChart({ series, nTicks, tick, windows, onSeek }: Props) {
  return (
    <figure className="chart">
      <figcaption>
        <strong>Disruption index</strong>
        <span className="muted"> How upset residents are, from 0 to 100. Higher is worse. Shaded: a disruption is active.</span>
      </figcaption>
      <ul className="legend">
        {SERIES.map((s) => (
          <li key={s.key}>
            <span className={`swatch line ${s.className}`} />
            {s.label}
          </li>
        ))}
      </ul>
      <LineChart
        lines={SERIES.map((s) => ({ key: s.key, label: s.label, className: s.className, points: series[s.key] ?? [] }))}
        nTicks={nTicks}
        tick={tick}
        windows={windows}
        onSeek={onSeek}
        label="Disruption index over time for the whole town and each zone"
      />
      <p className="hint">Along the bottom: ticks (4 make a day). Click the chart to jump to that moment.</p>
    </figure>
  );
}
