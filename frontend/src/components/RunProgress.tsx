import { useEffect, useState } from 'react';
import { fetchRun, type RunStatusResponse } from '../api';

interface Props {
  runId: string;
  /** Called once the run is complete or stopped with ticks to show. */
  onReady: (run: RunStatusResponse) => void;
  onSettled: () => void;
}

const POLL_MS = 1000;

/** Polls a run's status until it completes or fails. */
export default function RunProgress({ runId, onReady, onSettled }: Props) {
  const [run, setRun] = useState<RunStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    async function poll() {
      try {
        const r = await fetchRun(runId);
        if (cancelled) return;
        setRun(r);
        setError(null);
        if (r.status === 'complete' || (r.status === 'stopped' && r.ticks_done > 0)) {
          onSettled();
          onReady(r);
          return;
        }
        if (r.status === 'failed' || r.status === 'stopped') {
          onSettled();
          return;
        }
      } catch (e) {
        if (cancelled) return;
        setError((e as Error).message);
      }
      timer = window.setTimeout(poll, POLL_MS);
    }

    void poll();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // Callbacks are read at settle time; polling restarts only for a new run.
  }, [runId]);

  const pct = run && run.n_ticks > 0 ? Math.round((run.ticks_done / run.n_ticks) * 100) : 0;

  return (
    <section className="card progress-card">
      <h2>Run {runId}</h2>
      {!run && !error && <p>Checking status…</p>}
      {run && (
        <>
          <p>
            Status: <span className={`status status-${run.status}`}>{run.status}</span>
          </p>
          {(run.status === 'pending' || run.status === 'running') && (
            <>
              <progress max={run.n_ticks || 1} value={run.ticks_done} />
              <p className="hint">
                {run.ticks_done} of {run.n_ticks} ticks done ({pct}%)
              </p>
            </>
          )}
          {run.status === 'failed' && <p className="bad">Run failed: {run.failure_reason ?? 'no reason given'}</p>}
          {run.status === 'stopped' && run.ticks_done === 0 && <p className="bad">Run stopped before any tick finished.</p>}
        </>
      )}
      {error && <p className="bad">Could not read status: {error}. Retrying…</p>}
    </section>
  );
}
