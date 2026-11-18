// A run at its worst moment, for the small towns on Runs and Compare.
import { useEffect, useState } from 'react';
import { fetchAgents, fetchDecisions, fetchMapFor, type AgentState, type CityMap, type RunConfig } from '../api';
import { quoteOf } from './words';

/** A resident's home is where they are on the first night, as in the Viewer. */
const FIRST_NIGHT = 3;

export interface WorstMoment {
  map: CityMap;
  tick: number | null;
  agents: AgentState[] | null;
  homes: Map<number, number> | null;
}

/** The run's town, and with a peak its residents at that tick and their homes. Null while loading or on error. */
export function useWorstMoment(runId: string | null, config: RunConfig | null, peak: number | null): WorstMoment | null {
  const [moment, setMoment] = useState<WorstMoment | null>(null);
  useEffect(() => {
    setMoment(null);
    if (!runId || !config) return;
    let gone = false;
    const withHomes = (config.n_ticks ?? 0) > FIRST_NIGHT;
    Promise.all([
      fetchMapFor(config),
      peak === null ? null : fetchAgents(runId, peak),
      peak === null || !withHomes ? null : fetchAgents(runId, FIRST_NIGHT),
    ])
      .then(([map, agents, night]) => {
        if (gone) return;
        const homes = night ? new Map(night.map((a) => [a.agent_id, a.place_id])) : null;
        setMoment({ map, tick: peak, agents, homes });
      })
      .catch(() => {});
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
