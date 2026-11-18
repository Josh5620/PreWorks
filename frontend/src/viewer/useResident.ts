import { useEffect, useState } from 'react';
import { fetchResident, plainError, type ResidentDetail } from '../api';

/** One resident across the run; while a run is written, loaded again as it grows. */
export function useResident(runId: string, agentId: number | null, done: number): { detail: ResidentDetail | null; error: string | null } {
  const [detail, setDetail] = useState<ResidentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setDetail(null);
    setError(null);
  }, [agentId]);
  useEffect(() => {
    if (agentId === null) return;
    let gone = false;
    fetchResident(runId, agentId)
      .then((d) => !gone && setDetail(d))
      .catch((e: Error) => !gone && setError(plainError(e.message)));
    return () => {
      gone = true;
    };
  }, [runId, agentId, done]);
  // The last resident's story must not show under a newly picked one while it loads.
  return { detail: detail?.agent_id === agentId ? detail : null, error };
}
