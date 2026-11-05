import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchAgents, fetchDecisions, fetchFrame, type AgentState, type DecisionEntry, type Frame } from '../api';

export interface TickData {
  frame: Frame | null;
  agents: AgentState[];
  decisions: DecisionEntry[];
}

/** Per-tick movement, residents and decisions, fetched once and kept. `done` is how many ticks exist. */
export function useTickData(runId: string, done: number) {
  const cache = useRef(new Map<number, TickData>());
  const pending = useRef(new Set<number>());
  const lastDone = useRef(done);
  const [version, setVersion] = useState(0);

  // While a run is written, the newest tick's AI outcomes can still change (lost becomes re-queued),
  // so drop it from the cache when the next tick lands.
  useEffect(() => {
    if (done > lastDone.current && lastDone.current > 0) cache.current.delete(lastDone.current - 1);
    lastDone.current = done;
  }, [done]);

  const ensure = useCallback(
    (t: number) => {
      if (t < 0 || t >= done || cache.current.has(t) || pending.current.has(t)) return;
      pending.current.add(t);
      Promise.all([fetchFrame(runId, t), fetchAgents(runId, t), fetchDecisions(runId, t)])
        .then(([frame, agents, decisions]) => {
          cache.current.set(t, { frame, agents: [...agents].sort((a, b) => a.agent_id - b.agent_id), decisions });
          setVersion((v) => v + 1);
        })
        .catch(() => {
          // Leave it uncached; the next ensure() tries again.
        })
        .finally(() => pending.current.delete(t));
    },
    [runId, done],
  );

  const get = useCallback((t: number): TickData | null => cache.current.get(t) ?? null, []);
  return { get, ensure, version };
}
