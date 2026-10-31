import { useEffect, useState } from 'react';
import {
  STATUS_LABELS,
  fetchRun,
  plainError,
  runLabel,
  stopRun,
  type RunStatusResponse,
} from '../api';

interface Props {
  runId: string;
  /** Called once the run is complete or stopped with ticks to show. */
  onReady: (run: RunStatusResponse) => void;
  onSettled: () => void;
  onReuse: (run: RunStatusResponse) => void;
}

const POLL_MS = 1000;

/** Polls a run's status until it completes or fails, and lets it be stopped. */
export default function RunProgress({ runId, onReady, onSettled, onReuse }: Props) {
  const [run, setRun] = useState<RunStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const [stopError, setStopError] = useState<string | null>(null);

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

  async function handleStop() {
    setStopping(true);
    setStopError(null);
    try {
      await stopRun(runId);
      onSettled();
    } catch (e) {
      setStopping(false);
      setStopError(plainError((e as Error).message));
    }
  }

  const pct = run && run.n_ticks > 0 ? Math.round((run.ticks_done / run.n_ticks) * 100) : 0;
  const active = run?.status === 'pending' || run?.status === 'running';

  return (
    <section className="card progress-card">
      <h2>{run ? runLabel(run) : 'Run'}</h2>
      {!run && !error && <p>Checking status…</p>}
      {run && (
        <>
          <p>
            Status: <span className={`status status-${run.status}`}>{STATUS_LABELS[run.status]}</span>
          </p>
          {active && (
            <>
              <progress max={run.n_ticks || 1} value={run.ticks_done} />
              <p className="hint">
                {run.ticks_done} of {run.n_ticks} ticks done ({pct}%)
              </p>
              <button type="button" onClick={handleStop} disabled={stopping}>
                {stopping ? 'Stopping…' : 'Stop run'}
              </button>
              {stopping && <p className="hint">The run stops once the tick it is working on is finished.</p>}
              {stopError && <p className="bad">{stopError}</p>}
            </>
          )}
          {run.status === 'failed' && <p className="bad">Run failed: {plainError(run.failure_reason ?? 'no reason given')}</p>}
          {run.status === 'stopped' && run.ticks_done === 0 && <p className="bad">Run stopped before any tick finished.</p>}
          {!active && (
            <button type="button" onClick={() => onReuse(run)}>
              Reuse these settings
            </button>
          )}
        </>
      )}
      {error && <p className="bad">Could not read status: {error}. Retrying…</p>}
    </section>
  );
}
