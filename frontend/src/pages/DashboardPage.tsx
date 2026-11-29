import { useEffect, useMemo, useState } from 'react';
import { fetchReport, fetchStats, isOldTown, listRuns, plainError, runLabel, type RunListItem } from '../api';
import type { RunReport } from '../generated/types';
import { madeText } from '../lib/words';
import { href } from '../router';
import { StatusBadge } from '../ui/kit';
import '../styles/report.css';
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
          <section className="card dash-section" aria-labelledby="dash-latest">
            <h2 id="dash-latest">Latest run</h2>
            {latest ? (
              <>
                <p>
                  <b>{runLabel(latest)}</b>
                </p>
                {rep ? (
                  <>
                    <p>
                      Disruption index: average {Math.round(rep.mean_index)}, peak {Math.round(rep.peak_index)} of 100
                    </p>
                    <p>
                      Upset at the worst moment: {Math.round(rep.upset_at_peak)} of {rep.residents} residents
                    </p>
                  </>
                ) : (
                  <p className="subtle">Loading…</p>
                )}
                <div className="row">
                  <a className="btn" href={href({ name: 'run', id: latest.run_id })}>
                    Open in Viewer
                  </a>
                  <a className="btn" href={href({ name: 'report', id: latest.run_id })}>
                    Run report
                  </a>
                </div>
              </>
            ) : (
              <>
                <p>No finished runs yet.</p>
                <a className="btn" href={href({ name: 'new', from: null })}>
                  New run
                </a>
              </>
            )}
          </section>

          <section className="card dash-recent" aria-labelledby="dash-recent">
            <div className="dash-section">
              <h2 id="dash-recent">Recent runs</h2>
            </div>
            {recent.length > 0 && (
              <div className="tablewrap">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Name</th>
                      <th scope="col">Status</th>
                      <th scope="col">Started</th>
                      <th scope="col" className="n">
                        Index
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {recent.map((r) => (
                      <tr key={r.run_id}>
                        <td className="name">
                          <a href={href({ name: 'run', id: r.run_id })}>{runLabel(r)}</a>
                        </td>
                        <td>
                          <StatusBadge status={r.status} invalid={r.invalid} done={r.ticks_done} total={r.n_ticks} />
                        </td>
                        <td className="date">{madeText(r.created_at)}</td>
                        <td className="n">{reports[r.run_id] ? Math.round(reports[r.run_id].mean_index) : '–'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="dash-foot">
              <a href={href({ name: 'runs' })}>All runs</a>
            </div>
          </section>

          <section className="card tiles" aria-label="Totals">
            {stats.map(([label, value]) => (
              <div className="tile" key={label}>
                <h2>{label}</h2>
                <p className="big num">{value}</p>
              </div>
            ))}
          </section>
        </>
      )}
    </div>
  );
}
