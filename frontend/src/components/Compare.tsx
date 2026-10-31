import { useEffect, useMemo, useState } from 'react';
import {
  compareRuns,
  listRuns,
  mapSeedOf,
  plainError,
  residentsLabel,
  runLabel,
  tickLabel,
  type CompareRun,
  type IndexSeries,
  type RunListItem,
} from '../api';
import LineChart, { niceMax, type ChartWindow } from './LineChart';

const SCOPES: { key: keyof IndexSeries; label: string }[] = [
  { key: 'all', label: 'Whole town' },
  { key: 'inner', label: 'Inner city' },
  { key: 'established', label: 'Established suburbs' },
  { key: 'outer', label: 'Outer suburbs' },
];
const LINE_CLASSES = ['series-all', 'series-1', 'series-2', 'series-3'];
export const MAX_COMPARED = LINE_CLASSES.length;
// Two means closer than this read the same at the one decimal place the table shows.
const TIE = 0.05;

interface Props {
  /** Runs to start with ticked. */
  initial?: string[];
  onOpen: (runId: string) => void;
}

function worst(runs: CompareRun[], scope: keyof IndexSeries): CompareRun | null {
  const sorted = [...runs].sort((a, b) => b.summary[scope].mean - a.summary[scope].mean);
  return sorted[0].summary[scope].mean - sorted[1].summary[scope].mean < TIE ? null : sorted[0];
}

function verdict(runs: CompareRun[]): string {
  const top = worst(runs, 'all');
  if (!top) return 'Overall, these runs came out about the same.';
  const mean = top.summary.all.mean.toFixed(1);
  if (runs.length > 2) return `Overall, ${runLabel(top.run)} was the worst, averaging ${mean}.`;
  const other = runs[0] === top ? runs[1] : runs[0];
  return `Overall, ${runLabel(top.run)} was worse, averaging ${mean} against ${other.summary.all.mean.toFixed(1)}.`;
}

/** What could make the comparison mislead, in words. */
function notices(runs: CompareRun[]): string[] {
  const out: string[] = [];
  const same = (read: (r: CompareRun) => unknown) => new Set(runs.map(read)).size === 1;
  if (!same((r) => r.run.config.seed)) {
    out.push('These runs have different residents (different seeds), so part of the difference comes from who lives there.');
  }
  if (!same((r) => mapSeedOf(r.run.config))) {
    out.push('These runs use different maps, so part of the difference comes from the layout of the town.');
  }
  if (!same((r) => r.run.n_ticks)) {
    out.push('These runs have different lengths, so their averages cover different stretches of time.');
  }
  if (!same((r) => residentsLabel(r.run.config))) {
    out.push('Some of these runs use made-up test residents and others use survey responses.');
  }
  if (!same((r) => r.run.decider)) {
    out.push('These runs were decided differently (AI and no AI), so the results are not like for like.');
  }
  return out;
}

export default function Compare({ initial = [], onOpen }: Props) {
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  const [selected, setSelected] = useState<string[]>(initial);
  const [compared, setCompared] = useState<CompareRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    listRuns()
      .then((r) => !cancelled && setRuns(r))
      .catch((e: Error) => !cancelled && setError(plainError(e.message)));
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (selected.length < 2) {
      setCompared(null);
      return;
    }
    let cancelled = false;
    setError(null);
    compareRuns(selected)
      .then((r) => !cancelled && setCompared(r.runs))
      .catch((e: Error) => {
        if (cancelled) return;
        setCompared(null);
        setError(plainError(e.message));
      });
    return () => {
      cancelled = true;
    };
  }, [selected]);

  const usable = useMemo(() => (runs ?? []).filter((r) => r.status === 'complete' && !r.invalid), [runs]);
  const left = (runs?.length ?? 0) - usable.length;

  function toggle(runId: string) {
    setSelected((now) => (now.includes(runId) ? now.filter((id) => id !== runId) : [...now, runId]));
  }

  const yMax = useMemo(() => {
    if (!compared) return 10;
    return niceMax(Math.max(...compared.flatMap((c) => SCOPES.map((s) => c.summary[s.key].peak))));
  }, [compared]);

  // Shade the disruption windows only when every run shares them.
  const windows: ChartWindow[] = useMemo(() => {
    if (!compared) return [];
    const of = (c: CompareRun) =>
      (c.run.config.disruptions as { start_tick: number; duration: number }[] | undefined) ?? [];
    const texts = new Set(compared.map((c) => JSON.stringify(of(c).map((d) => [d.start_tick, d.duration]))));
    if (texts.size !== 1) return [];
    return of(compared[0]).map((d) => ({ start: d.start_tick, end: d.start_tick + d.duration }));
  }, [compared]);

  const nTicks = compared ? Math.max(...compared.map((c) => c.run.n_ticks)) : 1;
  const warnings = compared ? notices(compared) : [];

  return (
    <div className="compare">
      <section className="card compare-picker">
        <h2>Compare runs</h2>
        <p className="hint">Tick two or more finished runs, up to {MAX_COMPARED}, to see them side by side.</p>
        {runs && usable.length === 0 && <p className="hint">No finished runs yet. Start one with New run.</p>}
        <ul>
          {usable.map((run) => {
            const checked = selected.includes(run.run_id);
            return (
              <li key={run.run_id}>
                <label title={run.run_id}>
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={!checked && selected.length >= MAX_COMPARED}
                    onChange={() => toggle(run.run_id)}
                  />
                  <span>
                    {runLabel(run)}
                    {run.created_at && (
                      <span className="muted small-text"> {new Date(run.created_at).toLocaleString()}</span>
                    )}
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
        {left > 0 && (
          <p className="hint">
            {left} {left === 1 ? 'run is' : 'runs are'} not listed because a run must finish, with enough valid
            decisions, to be compared fairly.
          </p>
        )}
      </section>

      {error && (
        <p className="bad card" role="alert">
          {error}
        </p>
      )}

      {compared && (
        <>
          <section className="card">
            <h2>Results</h2>
            <p className="compare-verdict">{verdict(compared)}</p>
            <div className="table-scroll">
              <table className="compare-table">
                <thead>
                  <tr>
                    <th scope="col">Average upset, 0 to 100</th>
                    {compared.map((c) => (
                      <th key={c.run.run_id} scope="col">
                        <button type="button" className="link" onClick={() => onOpen(c.run.run_id)}>
                          {runLabel(c.run)}
                        </button>
                      </th>
                    ))}
                    {compared.length === 2 && <th scope="col">Difference</th>}
                  </tr>
                </thead>
                <tbody>
                  {SCOPES.map((scope) => {
                    const top = worst(compared, scope.key);
                    return (
                      <tr key={scope.key}>
                        <th scope="row">{scope.label}</th>
                        {compared.map((c) => {
                          const s = c.summary[scope.key];
                          return (
                            <td key={c.run.run_id} className={c === top ? 'worst' : undefined}>
                              <span className="num">{s.mean.toFixed(1)}</span>
                              <span className="muted small-text">
                                Highest {s.peak.toFixed(1)}, {tickLabel(s.peak_tick).toLowerCase()}
                              </span>
                            </td>
                          );
                        })}
                        {compared.length === 2 && (
                          <td>
                            <span className="num">
                              {Math.abs(compared[0].summary[scope.key].mean - compared[1].summary[scope.key].mean).toFixed(1)}
                            </span>
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="hint">Red marks the highest average in each row. Higher is worse.</p>
            {warnings.map((w) => (
              <p key={w} className="tool-note">
                {w}
              </p>
            ))}
            <p className="hint">
              Each run is one possible outcome. Before relying on a small difference, repeat both options with other seeds.
            </p>
          </section>

          <section className="card">
            <h2>Over time</h2>
            <ul className="legend">
              {compared.map((c, i) => (
                <li key={c.run.run_id}>
                  <span className={`swatch line ${LINE_CLASSES[i]}`} />
                  {runLabel(c.run)}
                </li>
              ))}
            </ul>
            <div className="compare-charts">
              {SCOPES.map((scope) => (
                <figure key={scope.key} className="chart">
                  <figcaption>
                    <strong>{scope.label}</strong>
                  </figcaption>
                  <LineChart
                    lines={compared.map((c, i) => ({
                      key: c.run.run_id,
                      label: runLabel(c.run),
                      className: LINE_CLASSES[i],
                      points: c.index[scope.key],
                    }))}
                    nTicks={nTicks}
                    windows={windows}
                    max={yMax}
                    label={`How upset residents were in ${scope.label}, one line per run`}
                  />
                </figure>
              ))}
            </div>
            <p className="hint">
              Along the bottom: ticks (4 make a day).{windows.length > 0 ? ' Shaded: a disruption is active.' : ''}
            </p>
          </section>
        </>
      )}
    </div>
  );
}
