// A run at its worst moment, for the small towns on Runs and Compare.
import { useEffect, useState } from 'react';
import { fetchAgents, fetchDecisions, fetchFrame, fetchMapFor, type AgentState, type CityMap, type Frame, type RunConfig } from '../api';
import { heatTick } from './upset';
import { quoteOf } from './words';

/** A resident's home is where they are on the first night, as in the Viewer. */
export const FIRST_NIGHT = 3;

export interface WorstMoment {
  map: CityMap;
  tick: number | null;
  agents: AgentState[] | null;
  homes: Map<number, number> | null;
  /** The movement at heatTick(tick), for street heat; null at none. */
  frame: Frame | null;
}

/** The run's town, and with a peak its residents at that tick, their homes and the movement behind street heat.
 *  Null while loading; 'failed' when the town itself can't be had. If only the residents fail, the town comes back
 *  plain (no tick, no residents). */
export function useWorstMoment(runId: string | null, config: RunConfig | null, peak: number | null): WorstMoment | 'failed' | null {
  const [moment, setMoment] = useState<WorstMoment | 'failed' | null>(null);
  useEffect(() => {
    setMoment(null);
    if (!runId || !config) return;
    let gone = false;
    const withHomes = (config.n_ticks ?? 0) > FIRST_NIGHT;
    fetchMapFor(config)
      .then((map): WorstMoment | Promise<WorstMoment> => {
        const plain = { map, tick: null, agents: null, homes: null, frame: null };
        if (peak === null) return plain;
        // a missing frame only loses the street heat
        const frame = fetchFrame(runId, heatTick(peak)).catch(() => null);
        return Promise.all([fetchAgents(runId, peak), withHomes ? fetchAgents(runId, FIRST_NIGHT) : null, frame])
          .then(([agents, night, frame]) => ({
            map,
            tick: peak,
            agents,
            homes: night ? new Map(night.map((a) => [a.agent_id, a.place_id])) : null,
            frame,
          }))
          .catch(() => plain);
      })
      .then((m) => !gone && setMoment(m))
      .catch(() => !gone && setMoment('failed'));
    return () => {
      gone = true;
    };
    // A run's config never changes; it is read with its id.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, peak]);
  return moment;
}

/** The most upset thing a resident said at the worst moment, looking back up to 8 quarter-days for the nearest words. */
export async function mostUpsetQuote(runId: string, peak: number): Promise<{ agentId: number; text: string; tick: number } | null> {
  for (let t = peak; t >= Math.max(0, peak - 8); t--) {
    const said = (await fetchDecisions(runId, t)).filter((d) => quoteOf(d) !== null);
    if (!said.length) continue;
    const top = said.reduce((a, b) => ((b.upset_raw ?? -1) > (a.upset_raw ?? -1) ? b : a));
    return { agentId: top.agent_id, text: quoteOf(top)!, tick: t };
  }
  return null;
}
