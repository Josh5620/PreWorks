import { useEffect, useState } from 'react';
import { deciderLabel, listRuns, type RunListItem } from '../api';

interface Props {
  selected: string | null;
  /** Bump to reload the list (e.g. after a run starts or finishes). */
  refreshKey: number;
  onOpen: (runId: string) => void;
  onNew: () => void;
}

function describe(run: RunListItem): string {
  const c = run.config ?? {};
  const parts: string[] = [];
  if (c.n_agents != null) parts.push(`${c.n_agents} agents`);
  if (c.n_ticks != null) parts.push(`${c.n_ticks} ticks`);
  if (c.disruptions) parts.push(`${c.disruptions.length} disruptions`);
  return parts.join(' · ');
}

export default function RunList({ selected, refreshKey, onOpen, onNew }: Props) {
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    listRuns()
      .then((r) => {
        if (cancelled) return;
        setRuns(r);
        setError(null);
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [refreshKey]);

  return (
    <nav className="run-list" aria-label="Runs">
      <div className="run-list-head">
        <h2>Runs</h2>
        <button type="button" className="primary small" onClick={onNew}>
          New run
        </button>
      </div>
      {error && <p className="bad small-text">Could not load runs: {error}</p>}
      {runs && runs.length === 0 && <p className="hint">No runs yet.</p>}
      <ul>
        {runs?.map((run) => (
          <li key={run.run_id}>
            <button
              type="button"
              className={run.run_id === selected ? 'run-item selected' : 'run-item'}
              onClick={() => onOpen(run.run_id)}
            >
              <span className="run-id">{run.run_id}</span>
              <span className={`status status-${run.status}`}>{run.status}</span>
              <span className="muted small-text">
                {run.invalid && (
                  <span className="badge badge-bad" title="More than 2% of its decisions were lost (D7)">
                    invalid
                  </span>
                )}{' '}
                {deciderLabel(run)}
              </span>
              <span className="muted small-text">
                {run.created_at ? new Date(run.created_at).toLocaleString() : ''} {describe(run)}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </nav>
  );
}
