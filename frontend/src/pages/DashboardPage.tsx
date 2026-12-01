import { useEffect, useState } from 'react';
import { fetchIndex, fetchReport, fetchStats, isOldTown, listRuns, plainError, runLabel, tickLabel, type RunListItem } from '../api';
import type { RunReport } from '../generated/types';
import { upsetColour } from '../lib/colour';
import { madeText, indexText } from '../lib/words';
import { href } from '../router';
import IndexChart from '../ui/IndexChart';
import '../styles/report.css';
import '../styles/dashboard.css';

/** How many finished runs the strip shows. */
const STRIP_RUNS = 10;

const oldestFirst = (a: RunListItem, b: RunListItem) => ((a.created_at ?? '') < (b.created_at ?? '') ? -1 : 1);
/** A bar's short name: the part before the colon, as in "Considerate (AI)". */
const shortName = (r: RunListItem) => runLabel(r).split(':')[0];

/** Dashboard: the first screen. The last finished runs as a strip of bars, the picked run's index below it. */
export default function DashboardPage() {
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reports, setReports] = useState<Record<string, RunReport>>({});
  const [series, setSeries] = useState<Record<string, number[]>>({});
  const [cost, setCost] = useState<number | null>(null);
  const [picked, setPicked] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    listRuns()
      .then((all) => alive && setRuns(all.filter((r) => !isOldTown(r.config)).sort(oldestFirst)))
      .catch((e) => alive && setError(plainError((e as Error).message)));
    return () => {
      alive = false;
    };
  }, []);

  const strip = (runs ?? []).filter((r) => r.status === 'complete').slice(-STRIP_RUNS);
  const running = (runs ?? []).filter((r) => r.status === 'running' || r.status === 'pending');
  const sel = strip.find((r) => r.run_id === picked) ?? strip[strip.length - 1] ?? null;

  useEffect(() => {
    if (!runs) return;
    let alive = true;
    for (const r of runs.filter((x) => x.status === 'complete').slice(-STRIP_RUNS)) {
      fetchReport(r.run_id)
        .then((rep) => alive && setReports((m) => ({ ...m, [r.run_id]: rep })))
        .catch(() => {}); // the bar shows a dash
    }
    // shortcut: one stats call per run, fine for tens of runs; add a totals endpoint if the list grows to hundreds
    Promise.all(runs.map((r) => fetchStats(r.run_id).then((s) => s.cost, () => null))).then(
      (c) => alive && setCost(c.some((v) => v === null) ? NaN : c.reduce((a: number, b) => a + (b ?? 0), 0)),
    );
    return () => {
      alive = false;
    };
  }, [runs]);

  const selId = sel?.run_id;
  useEffect(() => {
    if (!selId || series[selId]) return;
    let alive = true;
    fetchIndex(selId)
      .then((s) => {
        const values: number[] = [];
        for (const [t, v] of s.all) values[t] = v;
        if (alive) setSeries((m) => ({ ...m, [selId]: values }));
      })
      .catch(() => alive && setSeries((m) => ({ ...m, [selId]: [] })));
    return () => {
      alive = false;
    };
  }, [selId, series]);

  const count = (f: (r: RunListItem) => boolean) => (runs ?? []).filter(f).length;
  const totals: [string, string][] = runs
    ? [
        [String(runs.length), 'runs'],
        [String(count((r) => r.status === 'complete')), 'finished'],
        [String(count((r) => r.status === 'stopped' || r.status === 'failed')), 'stopped or failed'],
        [cost === null ? '…' : Number.isNaN(cost) ? '–' : `$${cost.toFixed(2)}`, 'AI cost so far'],
      ]
    : [];
  const top = Math.max(1, Math.ceil(Math.max(0, ...strip.map((r) => reports[r.run_id]?.mean_index ?? 0))));
  const rep = sel ? reports[sel.run_id] : undefined;
  const values = sel ? series[sel.run_id] : undefined;

  return (
    <div className="page dash">
      <div className="pagehead">
        <h1>Dashboard</h1>
        {runs && (
          <p className="dash-tot">
            {totals.map(([v, label]) => (
              <span key={label}>
                <b className="num">{v}</b> {label}
              </span>
            ))}
          </p>
        )}
        <div className="actions">
          <a className="btn primary" href={href({ name: 'new', from: null })}>
            New run
          </a>
        </div>
      </div>

      {error && runs === null ? (
        <div className="state" role="alert">
          <h2>Can’t reach the simulator</h2>
          <p>{error}</p>
        </div>
      ) : runs === null ? (
        <div className="state" aria-busy="true">
          <p>Loading…</p>
        </div>
      ) : strip.length === 0 ? (
        <div className="state">
          <h2>No finished runs yet</h2>
          <p>Place a disruption on the town and run it. Finished runs line up here.</p>
          <a className="btn primary" href={href({ name: 'new', from: null })}>
            New run
          </a>
        </div>
      ) : (
        <>
          <section className="dash-strip" aria-labelledby="dash-strip-h">
            <header>
              <h2 id="dash-strip-h">Last {strip.length} finished runs</h2>
              <p className="dash-hint">Bar height is each run’s average disruption index, out of 10. Pick a run to see it below.</p>
              <div className="dash-links">
                {running.map((r) => (
                  <a key={r.run_id} href={href({ name: 'run', id: r.run_id })}>
                    Running: {runLabel(r)}, {r.ticks_done} of {r.n_ticks}
                  </a>
                ))}
                <a href={href({ name: 'runs' })}>All runs</a>
              </div>
            </header>
            <div className="dash-plot">
              <div className="dash-axis" aria-hidden="true">
                <span style={{ bottom: '100%' }}>{top}</span>
                <span style={{ bottom: '50%' }}>{top / 2}</span>
                <span style={{ bottom: 0 }}>0</span>
              </div>
              <div className="dash-bars" role="group" aria-label="Pick a run">
                {strip.map((r) => {
                  const v = reports[r.run_id]?.mean_index;
                  return (
                    <button
                      key={r.run_id}
                      type="button"
                      className="dash-bar"
                      aria-pressed={r.run_id === sel?.run_id}
                      aria-label={`${runLabel(r)}, ${madeText(r.created_at)}: average index ${v === undefined ? 'loading' : indexText(v)} of 10`}
                      title={runLabel(r)}
                      onClick={() => setPicked(r.run_id)}
                    >
                      <span className="dash-col">
                        <span className="dash-val num mono">{v === undefined ? '–' : indexText(v)}</span>
                        <span className="dash-fill" style={{ height: `${((v ?? 0) / top) * 100}%`, background: v === undefined ? undefined : upsetColour(v / 10) }} />
                      </span>
                      <span className="dash-name">{shortName(r)}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </section>

          {sel && (
            <section className="dash-run" aria-labelledby="dash-run-h">
              <div className="dash-chart">
                <h2 id="dash-run-h">{runLabel(sel)}</h2>
                <p className="dash-hint">
                  {madeText(sel.created_at)}. Disruption index over the run, days with a disruption shaded
                  {rep && <>, peak on {tickLabel(rep.peak_tick).toLowerCase()}</>}.
                </p>
                {rep && values ? (
                  values.length ? (
                    <IndexChart values={values} nTicks={sel.n_ticks} disruptions={rep.disruptions} height={240} />
                  ) : (
                    <p className="subtle">The index for this run could not be loaded.</p>
                  )
                ) : (
                  <p className="subtle">Loading…</p>
                )}
              </div>
              <div className="dash-side">
                {rep ? (
                  <dl className="dash-figs">
                    <div>
                      <dt>Average index</dt>
                      <dd>
                        <span className="num mono">{indexText(rep.mean_index)}</span> <small>of 10</small>
                      </dd>
                    </div>
                    <div>
                      <dt>Peak index</dt>
                      <dd>
                        <span className="num mono">{indexText(rep.peak_index)}</span> <small>of 10</small>
                      </dd>
                    </div>
                    <div>
                      <dt>Upset at the worst moment</dt>
                      <dd>
                        <span className="num mono">{Math.round(rep.upset_at_peak)}</span> <small>of {rep.residents} residents</small>
                      </dd>
                    </div>
                    <div>
                      <dt>Days with a disruption</dt>
                      <dd>
                        <span className="num mono">{rep.disrupted_days}</span>
                      </dd>
                    </div>
                  </dl>
                ) : (
                  <p className="subtle">Loading…</p>
                )}
                <div className="dash-keys">
                  <a className="btn" href={href({ name: 'run', id: sel.run_id })}>
                    Open in Viewer
                  </a>
                  <a className="btn" href={href({ name: 'report', id: sel.run_id })}>
                    Run report
                  </a>
                </div>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
