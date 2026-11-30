import { isNight, type AgentState, type Frame } from '../api';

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

/** The home whose residents are most upset on average, preferring homes where two or more live
 *  (one person is a weak claim); null when even that home is near calm. */
export function worstHome(agents: AgentState[], homes: Map<number, number>): number | null {
  const sums = new Map<number, { sum: number; n: number }>();
  for (const a of agents) {
    const home = homes.get(a.agent_id);
    if (home === undefined) continue;
    const s = sums.get(home) ?? { sum: 0, n: 0 };
    s.sum += a.burden;
    s.n += 1;
    sums.set(home, s);
  }
  const all = [...sums];
  const pool = all.some(([, s]) => s.n >= 2) ? all.filter(([, s]) => s.n >= 2) : all;
  let best: [number, number] | null = null;
  for (const [home, s] of pool) if (!best || s.sum / s.n > best[1]) best = [home, s.sum / s.n];
  return best && best[1] >= 0.05 ? best[0] : null;
}

/** Steps residents lost on each road tile this quarter-day: one per pair of consecutive steps a resident spends on
 *  the same road tile. Only columns 0..residents-1: traffic-only columns have no upset to explain. */
export function streetHeat(frame: Frame | null, residents: number): Map<number, number> {
  const out = new Map<number, number>();
  if (!frame) return out;
  for (let k = 1; k < frame.steps.length; k++) {
    const prev = frame.steps[k - 1];
    const now = frame.steps[k];
    for (let i = 0; i < Math.min(residents, now.length); i++)
      if (now[i] >= 0 && now[i] === prev[i]) out.set(now[i], (out.get(now[i]) ?? 0) + 1);
  }
  return out;
}

/** Steps everyone (residents and traffic) lost on each road tile over these quarter-days; one not loaded adds nothing. */
export function heatSoFar(frames: (Frame | null)[]): Map<number, number> {
  const out = new Map<number, number>();
  for (const f of frames) for (const [t, n] of streetHeat(f, Infinity)) out.set(t, (out.get(t) ?? 0) + n);
  return out;
}

/** The heat view at the playhead (the last entry): the full sum once every quarter-day up to it is loaded (undefined:
 *  not yet), else the last full sum made at or before it, still loading. Never a total from later days. */
export function heatShown(
  frames: (Frame | null | undefined)[],
  last: { t: number; total: Map<number, number> } | null,
): { t: number; total: Map<number, number> | null; loading: boolean } {
  const t = frames.length - 1;
  if (frames.every((f) => f !== undefined)) return { t, total: heatSoFar(frames as (Frame | null)[]), loading: false };
  return last && last.t <= t ? { t: last.t, total: last.total, loading: true } : { t, total: null, loading: true };
}

/** Steps lost as none (0) or one of three steps, in thirds of the square root of n against the busiest road's count,
 *  so a few bad jams don't push every other road into the lightest step. */
export function scaledHeatStep(n: number, max: number): 0 | 1 | 2 | 3 {
  const r = Math.sqrt(n / max);
  return n < 1 ? 0 : r <= 1 / 3 ? 1 : r <= 2 / 3 ? 2 : 3;
}

/** Steps lost on a tile as none (0) or one of three heat steps: 1-2, 3-5, 6+ (drawn as deeper dark orange). */
export function heatStep(count: number): 0 | 1 | 2 | 3 {
  return count < 1 ? 0 : count < 3 ? 1 : count < 6 ? 2 : 3;
}

/** The quarter-day whose movement shows as street heat: a night has none, so the evening before it. */
export function heatTick(tick: number): number {
  return isNight(tick) ? tick - 1 : tick;
}
