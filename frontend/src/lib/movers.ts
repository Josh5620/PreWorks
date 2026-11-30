// Where each resident and car is at a playback step, in grid coordinates (a tile's centre is x + 0.5).
// The maths of the 2D map's posAt / onRoad, unchanged.
import type { AgentState, CityMap, Frame } from '../api';
import { xyOf } from './geometry';

export interface Mover { id: number; car: boolean; gx: number; gy: number; ux: number; uy: number }

export function moversAt(
  map: CityMap,
  frame: Frame | null,
  agents: AgentState[] | null,
  step: number,
): { movers: Mover[]; indoors: Map<number, number> } {
  const movers: Mover[] = [];
  const indoors = new Map<number, number>();
  const n = agents?.length ?? 0;
  const si = Math.max(0, Math.min(59, Math.floor(step)));
  const f = step - si;
  const posAt = (i: number, k: number): number | null => {
    if (frame && frame.steps[k]) return frame.steps[k][i];
    const a = agents?.[i];
    return a ? -1 - a.place_id : null;
  };
  // Slid towards the next tile, kept to the left (Malaysia), facing next minus this tile, else this minus the last.
  const onRoad = (i: number, p0: number) => {
    const p1 = posAt(i, Math.min(59, si + 1));
    const pm = si > 0 ? posAt(i, si - 1) : null;
    const [x0, y0] = xyOf(map, p0);
    const [x1, y1] = p1 !== null && p1 >= 0 ? xyOf(map, p1) : [x0, y0];
    let hx = x1 - x0;
    let hy = y1 - y0;
    if (!hx && !hy && pm !== null && pm >= 0) {
      const [xm, ym] = xyOf(map, pm);
      hx = x0 - xm;
      hy = y0 - ym;
    }
    const len = Math.hypot(hx, hy);
    const ux = len ? hx / len : 0;
    const uy = len ? hy / len : 0;
    return { gx: x0 + 0.5 + (x1 - x0) * f + uy * 0.2, gy: y0 + 0.5 + (y1 - y0) * f - ux * 0.2, ux, uy };
  };
  // traffic-only residents (no AI, no mood) are the frame columns past the agents
  const width = agents ? (frame?.steps[si]?.length ?? 0) : 0;
  for (let i = n; i < width; i++) {
    const p0 = posAt(i, si);
    if (p0 === null || p0 < 0) continue;
    movers.push({ id: -1 - i, car: true, ...onRoad(i, p0) });
  }
  for (let i = 0; i < n; i++) {
    const id = agents![i].agent_id;
    const p0 = posAt(i, si);
    if (p0 === null) continue;
    if (p0 < 0) indoors.set(id, -1 - p0);
    else movers.push({ id, car: false, ...onRoad(i, p0) });
  }
  return { movers, indoors };
}
