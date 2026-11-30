import { useEffect, useMemo, useState } from 'react';
import { fetchReport, fetchStats, isOldTown, listRuns, plainError, runLabel, type RunListItem } from '../api';
import type { RunReport } from '../generated/types';
import { madeText, indexText } from '../lib/words';
import { href } from '../router';
import { StatusBadge } from '../ui/kit';
import '../styles/dashboard.css';

const newest = (a: RunListItem, b: RunListItem) => ((a.created_at ?? '9999') < (b.created_at ?? '9999') ? 1 : -1);

/** Dashboard: the first screen. The latest finished run, the last few runs and the totals. */
export default function DashboardPage() {
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reports, setReports] = useState<Record<string, RunReport>>({});
  const [cost, setCost] = useState<number | null>(null);

  useEffect(() => {
    let alive = true;
    listRuns()
      .then((all) => alive && setRuns(all.filter((r) => !isOldTown(r.config)).sort(newest)))
      .catch((e) => alive && setError(plainError((e as Error).message)));
    return () => {
      alive = false;
    };
  }, []);

  const recent = useMemo(() => runs?.slice(0, 5) ?? [], [runs]);
  const latest = runs?.find((r) => r.status === 'complete') ?? null;

  useEffect(() => {
    if (!runs) return;
    let alive = true;
    const ids = new Set(recent.filter((r) => r.status === 'complete').map((r) => r.run_id));
    if (latest) ids.add(latest.run_id);
    for (const id of ids) {
      fetchReport(id)
        .then((rep) => alive && setReports((m) => ({ ...m, [id]: rep })))
        .catch(() => {}); // the row shows a dash
    }
    // shortcut: one stats call per run, fine for tens of runs; add a totals endpoint if the list grows to hundreds
    Promise.all(runs.map((r) => fetchStats(r.run_id).then((s) => s.cost, () => 0))).then((c) => alive && setCost(c.reduce((a, b) => a + b, 0)));
    return () => {
      alive = false;
    };
  }, [runs, recent, latest]);

  const rep = latest ? reports[latest.run_id] : undefined;
  const count = (f: (r: RunListItem) => boolean) => (runs ?? []).filter(f).length;
  const stats: [string, string][] = runs
    ? [
        ['Runs', String(runs.length)],
        ['Finished', String(count((r) => r.status === 'complete'))],
        ['Stopped or failed', String(count((r) => r.status === 'stopped' || r.status === 'failed'))],
        ['AI cost so far', cost === null ? '…' : `$${cost.toFixed(2)}`],
      ]
    : [];

  return (
    <div className="page">
      <div className="pagehead">
        <h1>Dashboard</h1>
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
      ) : (
        <>
          <section className="dash-latest" aria-labelledby="dash-latest">
            <div className="dash-latesthead">
              <h2 id="dash-latest">Latest run</h2>
              {latest && <p className="dash-runname">{runLabel(latest)}</p>}
              {latest && (
                <div className="dash-keys">
                  <a className="btn" href={href({ name: 'run', id: latest.run_id })}>
                    Open in Viewer
                  </a>
                  <a className="btn" href={href({ name: 'report', id: latest.run_id })}>
                    Run report
                  </a>
                </div>
              )}
            </div>
            {latest ? (
              rep ? (
                <dl className="dash-figs">
                  <div className="dash-lead">
                    <dt>Disruption index, average</dt>
                    <dd>
                      <span className="reading">{indexText(rep.mean_index)}</span>
                      <span className="dash-unit">of 10</span>
                    </dd>
                  </div>
                  <div>
                    <dt>Peak</dt>
                    <dd>
                      <span className="num dash-val">{indexText(rep.peak_index)}</span>
                      <span className="dash-unit">of 10</span>
                    </dd>
                  </div>
                  <div>
                    <dt>Upset at the worst moment</dt>
                    <dd>
                      <span className="num dash-val">{Math.round(rep.upset_at_peak)}</span>
                      <span className="dash-unit">of {rep.residents} residents</span>
                    </dd>
                  </div>
                </dl>
              ) : (
                <p className="subtle dash-wait">Loading…</p>
              )
            ) : (
              <div className="dash-none">
                <p>No finished runs yet.</p>
                <a className="btn" href={href({ name: 'new', from: null })}>
                  New run
                </a>
              </div>
            )}
          </section>

          <section className="dash-recent" aria-labelledby="dash-recent">
            <header>
              <h2 id="dash-recent">Recent runs</h2>
              <a className="dash-all" href={href({ name: 'runs' })}>
                All runs
              </a>
            </header>
            {recent.length > 0 && (
              <ol className="dash-trail">
                {recent.map((r) => (
                  <li key={r.run_id}>
                    <span className="date">{madeText(r.created_at)}</span>
                    <a className="name" href={href({ name: 'run', id: r.run_id })}>
                      {runLabel(r)}
                    </a>
                    <StatusBadge status={r.status} invalid={r.invalid} done={r.ticks_done} total={r.n_ticks} />
                    <span className="dash-index">
                      <span className="sr">Index </span>
                      <span className="num">{reports[r.run_id] ? indexText(reports[r.run_id].mean_index) : '–'}</span>
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </section>

          <section className="dash-totals" aria-label="Totals">
            <dl>
              {stats.map(([label, value]) => (
                <div className="dash-total" key={label}>
                  <dt>{label}</dt>
                  <dd className="num">{value}</dd>
                </div>
              ))}
            </dl>
          </section>
        </>
      )}
    </div>
  );
}
