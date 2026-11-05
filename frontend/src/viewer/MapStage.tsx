import { useEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent } from 'react';
import { isNight, type AgentState, type CityMap, type ConfigDisruption, type Frame } from '../api';
import { dotColour, magentaStep, token } from '../lib/colour';
import { board, diamond, numberTag, roundel, signLabel, type SignState } from '../lib/draw';
import { BLOCK, isActive, placesById, slowTiles, xyOf } from '../lib/geometry';

export interface WorstBlock {
  bx: number;
  by: number;
  label: string;
}

export interface Insets {
  top: number;
  right: number;
  bottom: number;
  left: number;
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
    const W = map.width;
    const H = map.height;
    const aw = size.w - insets.left - insets.right;
    const ah = size.h - insets.top - insets.bottom;
    const ts = Math.max(6, Math.min(aw / W, ah / H));
    const ox = insets.left + (aw - ts * W) / 2;
    const oy = insets.top + (ah - ts * H) / 2;
    view.current = { ox, oy, ts };
    const X = (x: number) => ox + (x + 0.5) * ts;
    const Y = (y: number) => oy + (y + 0.5) * ts;
    const C = {
      ground: token('--ground'),
      road: token('--road'),
      lane: token('--lane'),
      navy: token('--navy'),
      ink: token('--ink'),
      orange: token('--orange'),
      yellow: token('--yellow'),
      red: token('--red'),
      tree: token('--b-tree'),
      kind: {
        home: token('--b-home'),
        work: token('--b-work'),
        shop: token('--b-shop'),
        civic: token('--b-civic'),
        park: token('--b-park'),
      } as Record<string, string>,
    };

    ctx.fillStyle = C.ground;
    ctx.fillRect(0, 0, size.w, size.h);
    // roads and lane markings
    ctx.fillStyle = C.road;
    for (let y = 0; y < H; y += BLOCK) ctx.fillRect(ox, oy + y * ts, W * ts, ts);
    for (let x = 0; x < W; x += BLOCK) ctx.fillRect(ox + x * ts, oy, ts, H * ts);
    ctx.save();
    ctx.strokeStyle = C.lane;
    ctx.globalAlpha = 0.9;
    ctx.lineWidth = Math.max(1, ts * 0.06);
    ctx.setLineDash([ts * 0.34, ts * 0.3]);
    ctx.beginPath();
    for (let y = 0; y < H; y += BLOCK) {
      ctx.moveTo(ox + ts * 0.2, oy + (y + 0.5) * ts);
      ctx.lineTo(ox + (W - 0.2) * ts, oy + (y + 0.5) * ts);
    }
    for (let x = 0; x < W; x += BLOCK) {
      ctx.moveTo(ox + (x + 0.5) * ts, oy + ts * 0.2);
      ctx.lineTo(ox + (x + 0.5) * ts, oy + (H - 0.2) * ts);
    }
    ctx.stroke();
    ctx.restore();

    // buildings; homes shaded in clear steps by the most upset person living there
    const burdenOf = new Map((agents ?? []).map((a) => [a.agent_id, a.burden]));
    const homeUpset = new Map<number, number>();
    if (homes) for (const [id, pid] of homes) homeUpset.set(pid, Math.max(homeUpset.get(pid) ?? 0, burdenOf.get(id) ?? 0));
    const g = ts * 0.07;
    for (const p of map.places) {
      const [x0, y0] = xyOf(map, p.building);
      const x = ox + x0 * ts + g;
      const y = oy + y0 * ts + g;
      const s = ts - g * 2;
      ctx.fillStyle = C.kind[p.kind] ?? C.kind.home;
      ctx.fillRect(x, y, s, s);
      const v = homeUpset.get(p.place_id);
      if (v !== undefined && v >= 1 / 7) {
        const { colour, step: k } = magentaStep(v);
        ctx.save();
        ctx.globalAlpha = 0.35 + k * 0.1;
        ctx.fillStyle = colour;
        ctx.fillRect(x, y, s, s);
        ctx.restore();
      }
      if (p.kind === 'park') {
        ctx.fillStyle = C.tree;
        ctx.beginPath();
        ctx.arc(x + s / 2, y + s / 2, s * 0.22, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // disruption areas under the residents
    for (const d of disruptions) {
      if (!isActive(d, tick)) continue;
      if (d.kind === 'construction') {
        const p = d.place_id != null ? places.get(d.place_id) : undefined;
        if (!p) continue;
        ctx.save();
        ctx.globalAlpha = 0.18;
        ctx.fillStyle = C.orange;
        for (const t of slowTiles(map, p.building, d.severity)) {
          const [x, y] = xyOf(map, t);
          ctx.fillRect(ox + x * ts, oy + y * ts, ts, ts);
        }
        const [bx, by] = xyOf(map, p.building);
        ctx.globalAlpha = 0.4;
        ctx.fillRect(ox + bx * ts + g, oy + by * ts + g, ts - 2 * g, ts - 2 * g);
        ctx.restore();
      } else if (d.kind === 'road_closure') {
        ctx.save();
        for (const t of d.tiles ?? []) {
          const [x, y] = xyOf(map, t);
          ctx.globalAlpha = 0.38;
          ctx.fillStyle = C.yellow;
          ctx.fillRect(ox + x * ts, oy + y * ts, ts, ts);
        }
        ctx.restore();
      }
    }
    if (isNight(tick)) {
      ctx.save();
      ctx.globalAlpha = 0.09;
      ctx.fillStyle = C.navy;
      ctx.fillRect(ox, oy, W * ts, H * ts);
      ctx.restore();
    }

    // the most upset block, outlined with a sign naming it
    if (worst) {
      ctx.save();
      ctx.strokeStyle = C.navy;
      ctx.lineWidth = 2.5;
      ctx.setLineDash([6, 4]);
      const x = ox + (worst.bx * BLOCK + 0.6) * ts;
      const y = oy + (worst.by * BLOCK + 0.6) * ts;
      ctx.strokeRect(x, y, (BLOCK - 0.2) * ts, (BLOCK - 0.2) * ts);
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
      const col = dotColour(a.burden);
      if (road) {
        // keep to the left of the road, as in Malaysia
        cx += dy * ts * 0.2;
        cy += -dx * ts * 0.2;
        // a short navy trail behind them, so pink only ever means upset
        ctx.save();
        ctx.strokeStyle = C.navy;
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
        ctx.strokeStyle = C.navy;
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
        ctx.strokeStyle = C.navy;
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
          ctx.strokeStyle = C.navy;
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
        ctx.strokeStyle = C.navy;
        ctx.beginPath();
        ctx.arc(d.x, d.y, rad, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // signs on top
    disruptions.forEach((d, idx) => {
      const st = stateOf(d, tick);
      let at: [number, number] | null = null;
      if (d.kind === 'construction') {
        const p = d.place_id != null ? places.get(d.place_id) : undefined;
        if (!p) return;
        at = xyOf(map, p.building);
        diamond(ctx, X(at[0]), Y(at[1]), ts * 1.05, st);
      } else if (d.kind === 'roadblock') {
        const t = d.tiles?.[0];
        if (t === undefined) return;
        at = xyOf(map, t);
        board(ctx, X(at[0]), Y(at[1]), ts * 1.6, ts * 0.72, ['#ffffff', C.red], st);
      } else {
        const tiles = d.tiles ?? [];
        if (tiles.length < 2) return;
        const a = xyOf(map, tiles[0]);
        const b = xyOf(map, tiles[tiles.length - 1]);
        const across = a[1] === b[1];
        const bw = across ? ts * 0.42 : ts * 0.95;
        const bh = across ? ts * 0.95 : ts * 0.42;
        const sx = Math.sign(b[0] - a[0]) || 0;
        const sy = Math.sign(b[1] - a[1]) || 0;
        board(ctx, X(a[0]) - sx * ts * 0.4, Y(a[1]) - sy * ts * 0.4, bw, bh, [C.yellow, C.ink], st);
        board(ctx, X(b[0]) + sx * ts * 0.4, Y(b[1]) + sy * ts * 0.4, bw, bh, [C.yellow, C.ink], st);
        at = xyOf(map, tiles[Math.floor(tiles.length / 2)]);
        roundel(ctx, X(at[0]), Y(at[1]), ts * 0.52, st);
      }
      if (numbered && at) numberTag(ctx, X(at[0]) + ts * 0.75, Y(at[1]) - ts * 0.75, idx + 1);
    });

    // labels last so nothing paints over them
    if (worst) {
      signLabel(ctx, worst.label, ox + worst.bx * BLOCK * ts, oy + worst.by * BLOCK * ts - 26, size.w);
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
