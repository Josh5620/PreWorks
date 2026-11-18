import { useEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent } from 'react';
import { isNight, type AgentState, type CityMap, type ConfigDisruption, type Frame } from '../api';
import { upsetColour } from '../lib/colour';
import { signLabel, type SignState } from '../lib/draw';
import { isActive, placesById, xyOf } from '../lib/geometry';
import { drawAreas, drawSigns, drawTown, fitView, palette, type Insets } from '../lib/town';

export type { Insets };
export interface WorstBlock {
  bx: number;
  by: number;
  label: string;
}


interface Props {
  map: CityMap;
  disruptions: ConfigDisruption[];
  tick: number;
  /** 0-60, fractional while playing. */
  step: number;
  frame: Frame | null;
  /** Residents at the end of this tick, in agent-id order. */
  agents: AgentState[] | null;
  /** Each resident's home place. */
  homes: Map<number, number> | null;
  selected: number | null;
  worst: WorstBlock | null;
  insets: Insets;
  /** Number tags next to disruptions (the editor uses them). */
  numbered?: boolean;
  onPick?: (agentId: number | null) => void;
  label: string;
}

interface Drawn {
  id: number;
  x: number;
  y: number;
  road: boolean;
}

function stateOf(d: ConfigDisruption, tick: number): SignState {
  return isActive(d, tick) ? 'on' : tick < d.start_tick ? 'soon' : 'ended';
}

/** The town map on a canvas: roads, buildings, homes shaded by upset, signs and moving residents. */
export default function MapStage(props: Props) {
  const { map, disruptions, tick, step, frame, agents, homes, selected, worst, insets, numbered, onPick, label } = props;
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const drawn = useRef<Drawn[]>([]);
  const view = useRef({ ox: 0, oy: 0, ts: 16 });
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [tip, setTip] = useState<{ x: number; y: number; text: string; sub: string } | null>(null);
  const places = useMemo(() => placesById(map), [map]);

  useEffect(() => {
    const el = canvasRef.current?.parentElement;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || size.w === 0) return;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(size.w * dpr)) canvas.width = Math.round(size.w * dpr);
    if (canvas.height !== Math.round(size.h * dpr)) canvas.height = Math.round(size.h * dpr);
    const ctx = canvas.getContext('2d')!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const v = fitView(map, size.w, size.h, insets);
    const { ox, oy, ts } = v;
    view.current = v;
    // Where the grid sits, for the browser test to click exact tiles.
    canvas.dataset.grid = `${v.ox.toFixed(2)},${v.oy.toFixed(2)},${v.ts.toFixed(3)}`;
    const X = (x: number) => ox + (x + 0.5) * ts;
    const Y = (y: number) => oy + (y + 0.5) * ts;
    const C = palette();

    // buildings; homes shaded in clear steps by the most upset person living there
    const burdenOf = new Map((agents ?? []).map((a) => [a.agent_id, a.burden]));
    const homeUpset = new Map<number, number>();
    if (homes) for (const [id, pid] of homes) homeUpset.set(pid, Math.max(homeUpset.get(pid) ?? 0, burdenOf.get(id) ?? 0));
    drawTown(ctx, map, v, size.w, size.h, C, (pid) => homeUpset.get(pid));
    // disruption areas under the residents
    drawAreas(ctx, map, v, C, disruptions.filter((d) => isActive(d, tick)), places);
    if (isNight(tick)) {
      ctx.save();
      ctx.globalAlpha = 0.09;
      ctx.fillStyle = C.ink;
      ctx.fillRect(ox, oy, map.width * ts, map.height * ts);
      ctx.restore();
    }

    // the most upset block, outlined with a sign naming it
    if (worst) {
      ctx.save();
      ctx.strokeStyle = C.ink;
      ctx.lineWidth = 2.5;
      ctx.setLineDash([6, 4]);
      const x = ox + (worst.bx * map.block + 0.6) * ts;
      const y = oy + (worst.by * map.block + 0.6) * ts;
      ctx.strokeRect(x, y, (map.block - 0.2) * ts, (map.block - 0.2) * ts);
      ctx.restore();
    }

    // residents
    const list: Drawn[] = [];
    const n = agents?.length ?? 0;
    const si = Math.max(0, Math.min(59, Math.floor(step)));
    const f = step - si;
    const posAt = (i: number, k: number): number | null => {
      if (frame && frame.steps[k]) return frame.steps[k][i];
      const a = agents?.[i];
      return a ? -1 - a.place_id : null;
    };
    const tileXY = (pos: number): [number, number] | null => {
      if (pos >= 0) return xyOf(map, pos);
      const p = places.get(-1 - pos);
      return p ? xyOf(map, p.building) : null;
    };
    // traffic-only residents (no AI, no mood): small grey dots on the road, under everyone else
    const width = agents ? (frame?.steps[si]?.length ?? 0) : 0;
    ctx.save();
    ctx.globalAlpha = 0.45;
    ctx.fillStyle = C.ink;
    for (let i = n; i < width; i++) {
      const p0 = posAt(i, si);
      if (p0 === null || p0 < 0) continue;
      const p1 = posAt(i, Math.min(59, si + 1)) ?? p0;
      const [x0, y0] = xyOf(map, p0);
      const [x1, y1] = p1 >= 0 ? xyOf(map, p1) : [x0, y0];
      const dx = x1 - x0;
      const dy = y1 - y0;
      ctx.beginPath();
      ctx.arc(X(x0 + dx * f) + dy * ts * 0.2, Y(y0 + dy * f) - dx * ts * 0.2, ts * 0.22, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
    for (let i = 0; i < n; i++) {
      const a = agents![i];
      const p0 = posAt(i, si);
      if (p0 === null) continue;
      const p1 = posAt(i, Math.min(59, si + 1)) ?? p0;
      const xy0 = tileXY(p0);
      if (!xy0) continue;
      let x = xy0[0];
      let y = xy0[1];
      let dx = 0;
      let dy = 0;
      const road = p0 >= 0;
      if (road && p1 >= 0) {
        const xy1 = xyOf(map, p1);
        dx = xy1[0] - xy0[0];
        dy = xy1[1] - xy0[1];
        x += dx * f;
        y += dy * f;
      }
      let cx = X(x);
      let cy = Y(y);
      const col = upsetColour(a.burden);
      if (road) {
        // keep to the left of the road, as in Malaysia
        cx += dy * ts * 0.2;
        cy += -dx * ts * 0.2;
        // a short dark trail behind them, so warm colours only ever mean upset
        ctx.save();
        ctx.strokeStyle = C.ink;
        ctx.lineCap = 'round';
        ctx.lineWidth = ts * 0.12;
        let prev: [number, number] = [cx, cy];
        for (let k = 1; k <= 5; k++) {
          const q = posAt(i, si - k);
          if (q === null || q < 0 || si - k < 0) break;
          const [qx, qy] = xyOf(map, q);
          const nx = X(qx) + dy * ts * 0.2;
          const ny = Y(qy) - dx * ts * 0.2;
          ctx.globalAlpha = 0.32 * (1 - k / 6);
          ctx.beginPath();
          ctx.moveTo(prev[0], prev[1]);
          ctx.lineTo(nx, ny);
          ctx.stroke();
          prev = [nx, ny];
        }
        ctx.restore();
        const r = ts * 0.32;
        const lw = Math.max(1.3, ts * 0.07);
        ctx.beginPath();
        ctx.arc(cx, cy, r + lw, 0, Math.PI * 2);
        ctx.fillStyle = '#fff';
        ctx.fill();
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.fillStyle = col;
        ctx.fill();
        ctx.lineWidth = lw;
        ctx.strokeStyle = C.ink;
        ctx.stroke();
      } else {
        const k = i % 4;
        cx += (k % 2 ? 0.19 : -0.19) * ts;
        cy += (k > 1 ? 0.19 : -0.19) * ts;
        ctx.beginPath();
        ctx.arc(cx, cy, ts * 0.15, 0, Math.PI * 2);
        ctx.fillStyle = col;
        ctx.fill();
        ctx.lineWidth = Math.max(1, ts * 0.045);
        ctx.strokeStyle = C.ink;
        ctx.stroke();
      }
      list.push({ id: a.agent_id, x: cx, y: cy, road });
    }
    drawn.current = list;

    // the selected resident: their route this quarter-day, a ring and a name sign
    if (selected !== null && agents) {
      const i = agents.findIndex((a) => a.agent_id === selected);
      if (i >= 0 && frame) {
        const pts: [number, number][] = [];
        for (let k = 0; k < 60; k++) {
          const q = frame.steps[k]?.[i];
          if (q !== undefined && q >= 0) pts.push(xyOf(map, q));
        }
        if (pts.length) {
          ctx.save();
          ctx.strokeStyle = C.ink;
          ctx.lineWidth = Math.max(1.5, ts * 0.09);
          ctx.setLineDash([ts * 0.12, ts * 0.2]);
          ctx.lineCap = 'round';
          ctx.beginPath();
          pts.forEach((q, k) => (k ? ctx.lineTo(X(q[0]), Y(q[1])) : ctx.moveTo(X(q[0]), Y(q[1]))));
          ctx.stroke();
          ctx.restore();
        }
      }
      const d = list.find((o) => o.id === selected);
      if (d) {
        const rad = ts * (d.road ? 0.66 : 0.48);
        ctx.lineWidth = Math.max(3, ts * 0.16);
        ctx.strokeStyle = '#fff';
        ctx.beginPath();
        ctx.arc(d.x, d.y, rad, 0, Math.PI * 2);
        ctx.stroke();
        ctx.lineWidth = Math.max(2, ts * 0.1);
        ctx.strokeStyle = C.action;
        ctx.beginPath();
        ctx.arc(d.x, d.y, rad, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // signs on top
    drawSigns(ctx, map, v, C, disruptions, places, (d) => stateOf(d, tick), !!numbered);

    // labels last so nothing paints over them
    if (worst) {
      signLabel(ctx, worst.label, ox + worst.bx * map.block * ts, oy + worst.by * map.block * ts - 26, size.w);
    }
    if (selected !== null) {
      const d = list.find((o) => o.id === selected);
      if (d) signLabel(ctx, `Resident ${selected}`, d.x + ts * 0.7, d.y - ts * 1.6, size.w);
    }
  }, [map, disruptions, tick, step, frame, agents, homes, selected, worst, insets, numbered, size, places]);

  const nearest = (e: ReactMouseEvent): Drawn | null => {
    const b = canvasRef.current!.getBoundingClientRect();
    const mx = e.clientX - b.left;
    const my = e.clientY - b.top;
    let best: Drawn | null = null;
    let bd = Math.max(10, view.current.ts * 0.7);
    for (const d of drawn.current) {
      const dd = Math.hypot(d.x - mx, d.y - my);
      if (dd < bd) {
        bd = dd;
        best = d;
      }
    }
    return best;
  };

  return (
    <>
      <canvas
        ref={canvasRef}
        className="mapcanvas"
        role="img"
        aria-label={label}
        style={{ cursor: tip ? 'pointer' : 'default' }}
        onMouseMove={(e) => {
          if (!onPick) return;
          const d = nearest(e);
          if (!d) return setTip(null);
          const a = agents?.find((x) => x.agent_id === d.id);
          setTip({
            x: e.clientX,
            y: e.clientY,
            text: `Resident ${d.id}`,
            sub: `upset ${Math.round((a?.burden ?? 0) * 10)} of 10 · ${d.road ? 'on the move' : 'indoors'}`,
          });
        }}
        onMouseLeave={() => setTip(null)}
        onClick={(e) => {
          if (!onPick) return;
          const d = nearest(e);
          onPick(d ? d.id : null);
        }}
      />
      {tip && (
        <div className="tip" style={{ left: tip.x + 14, top: tip.y - 46 }}>
          {tip.text}
          <span>{tip.sub}</span>
        </div>
      )}
    </>
  );
}
