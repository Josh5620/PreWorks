import { useEffect, useState } from 'react';
import { STATUS_LABELS, listRuns, runLabel, type RunListItem } from '../api';

interface Props {
  selected: string | null;
  /** Bump to reload the list (e.g. after a run starts or finishes). */
  refreshKey: number;
  onOpen: (runId: string) => void;
  onNew: () => void;
  onCompare: () => void;
}

const ACTIVE_POLL_MS = 2000;

export default function RunList({ selected, refreshKey, onOpen, onNew, onCompare }: Props) {
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Reloads on request, and keeps reloading while any run is still going.
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    async function load() {
      try {
        const r = await listRuns();
        if (cancelled) return;
        setRuns(r);
        setError(null);
        if (r.some((run) => run.status === 'pending' || run.status === 'running')) {
          timer = window.setTimeout(load, ACTIVE_POLL_MS);
        }
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
    }
    void load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [refreshKey]);

  return (
    <nav className="run-list" aria-label="Runs">
      <div className="run-list-head">
        <h2>Runs</h2>
        <div className="run-list-actions">
          <button type="button" className="small" onClick={onCompare}>
            Compare
          </button>
          <button type="button" className="primary small" onClick={onNew}>
            New run
          </button>
        </div>
      </div>
      {error && <p className="bad small-text">Could not load runs: {error}</p>}
      {runs && runs.length === 0 && <p className="hint">No runs yet. Press New run to start one.</p>}
      <ul>
        {runs?.map((run) => (
          <li key={run.run_id}>
            <button
              type="button"
              className={run.run_id === selected ? 'run-item selected' : 'run-item'}
              title={run.run_id}
              onClick={() => onOpen(run.run_id)}
            >
              <span className="run-name">{runLabel(run)}</span>
              <span className={`status status-${run.status}`}>{STATUS_LABELS[run.status]}</span>
              <span className="muted small-text">
                {run.invalid && (
                  <span className="badge badge-bad" title="Too many AI replies failed, so this run is left out of comparisons">
                    invalid
                  </span>
                )}{' '}
                {run.created_at ? new Date(run.created_at).toLocaleString() : 'Not started yet'}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </nav>
  );
}
