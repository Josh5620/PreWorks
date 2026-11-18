import type { AgentState } from '../api';

/** A resident's or home's upset (0-1) as none (0) or one of four steps, calm to very upset. */
export function upsetStep(v: number): 0 | 1 | 2 | 3 | 4 {
  return v < 0.2 ? 0 : v < 0.4 ? 1 : v < 0.6 ? 2 : v < 0.8 ? 3 : 4;
}

/** Each home's upset: the highest burden of anyone living there (place id to 0-1). */
export function homeUpsetOf(agents: AgentState[], homes: Map<number, number>): Map<number, number> {
  const out = new Map<number, number>();
  for (const a of agents) {
    const home = homes.get(a.agent_id);
    if (home !== undefined) out.set(home, Math.max(out.get(home) ?? 0, a.burden));
  }
  return out;
}

/** The tick where an index series first reaches its highest value, or null for an empty series. */
export function peakOf(series: [number, number][]): number | null {
  let best: [number, number] | null = null;
  for (const p of series) if (!best || p[1] > best[1]) best = p;
  return best ? best[0] : null;
}
