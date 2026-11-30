import { useEffect, useLayoutEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent } from 'react';
import { isNight, tickLabel, type AgentState, type CityMap, type Place, type ConfigDisruption, type Frame } from '../api';
import { stepColour, token, upsetColour } from '../lib/colour';
import { drawPlace, terraceOf } from '../lib/buildings';
import { streetNear } from '../lib/names';
import { callout as drawCallout, roundRect, signLabel, type SignState } from '../lib/draw';
import { isActive, placeAtTile, placesById, xyOf } from '../lib/geometry';
import { homeUpsetOf, streetHeat, upsetStep } from '../lib/upset';
import { drawAreas, drawNames, drawSigns, signBoxes, drawTown, fitView, palette, prepCanvas, tileAtPoint, type Insets } from '../lib/town';
import { useSize } from '../lib/useSize';

export type { Insets };

const KIND_NAME = { home: 'Home', work: 'Workplace', shop: 'Shop', civic: 'Public building', park: 'Park' } as const;
const CARD_W = 232;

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
  /** The most upset home at the run's worst moment, ringed with a sign naming it. */
  worst: { placeId: number; label: string } | null;
  /** The picked resident's latest words and the quarter-day they said them, pinned to their home. */
  callout: { agentId: number; tick: number | null; quote: string | null } | null;
  insets: Insets;
  /** Number tags next to disruptions (the editor uses them). */
  numbered?: boolean;
  onPick?: (agentId: number | null) => void;
  label: string;
}

/** Where each resident is now: a dot on a road, or indoors at a place (not drawn). */
interface Drawn {
  id: number;
  x: number;
  y: number;
  road: boolean;
  place?: number;
}

function stateOf(d: ConfigDisruption, tick: number): SignState {
  return isActive(d, tick) ? 'on' : tick < d.start_tick ? 'soon' : 'ended';
}

/** The town map on a canvas: roads heated by time lost, buildings, homes ringed by upset, signs and moving residents. */
export default function MapStage(props: Props) {
  const { map, disruptions, tick, step, frame, agents, homes, selected, worst, callout, insets, numbered, onPick, label } = props;
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const drawn = useRef<Drawn[]>([]);
  const view = useRef({ ox: 0, oy: 0, ts: 16 });
  const size = useSize(() => canvasRef.current?.parentElement);
  const [hover, setHover] = useState<number | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<{ x: number; y: number; text: string; sub: string } | null>(null);
  const places = useMemo(() => placesById(map), [map]);
  const atTile = useMemo(() => placeAtTile(map), [map]);
  // the watched quarter-day's time lost per road tile; nothing at night
  const heat = useMemo(() => (isNight(tick) ? undefined : streetHeat(frame, agents?.length ?? 0)), [tick, frame, agents?.length]);


  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || size.w === 0) return;
    const ctx = prepCanvas(canvas, size.w, size.h);
    const v = fitView(map, size.w, size.h, insets);
    const { ox, oy, ts } = v;
    view.current = v;
    // Where the grid sits, for the browser test to click exact tiles.
    canvas.dataset.grid = `${v.ox.toFixed(2)},${v.oy.toFixed(2)},${v.ts.toFixed(3)}`;
    const X = (x: number) => ox + (x + 0.5) * ts;
    const Y = (y: number) => oy + (y + 0.5) * ts;
    const C = palette();
    const centre = (pid: number): [number, number] | null => {
      const p = places.get(pid);
      return p ? [X(p.building % map.width), Y(Math.floor(p.building / map.width))] : null;
    };

    // streets heated by time residents lost there; homes ringed in clear steps by the most upset person living there
    const homeUpset = homeUpsetOf(agents ?? [], homes ?? new Map());
    drawTown(ctx, map, v, size.w, size.h, C, { homeUpset, heat });
    // the hovered or opened building, raised: its flat drawing is covered first, then drawn unclipped with a longer wall
    const raised = open ?? hover;
    const rp = raised === null ? undefined : places.get(raised);
    if (rp) {
      ctx.save();
      ctx.fillStyle = C.ground;
      ctx.fillRect(ox + (rp.building % map.width) * ts, oy + Math.floor(rp.building / map.width) * ts, ts, ts);
      const u = homeUpset.get(rp.place_id);
      const st = u === undefined ? 0 : upsetStep(u);
      drawPlace(ctx, map, v, rp, rp.kind === 'home' ? terraceOf(map, rp.place_id) : null, rp.kind === 'home' && st ? stepColour(st) : undefined, ts * (open === rp.place_id ? 0.2 : 0.08));
      ctx.restore();
    }
    // disruption areas under the residents
    drawAreas(ctx, map, v, C, disruptions.filter((d) => isActive(d, tick)), places);
    const signs = signBoxes(map, v, disruptions, places, !!numbered);
    drawNames(ctx, map, v, signs);
    if (isNight(tick)) {
      ctx.save();
      ctx.globalAlpha = 0.12;
      ctx.fillStyle = C.ink;
      ctx.fillRect(ox, oy, map.width * ts, map.height * ts);
      ctx.restore();
    }

    // the most upset home at the worst moment, ringed
    const worstAt = worst ? centre(worst.placeId) : null;
    if (worstAt) {
      ctx.save();
      ctx.strokeStyle = C.ink;
      ctx.lineWidth = 2;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.arc(worstAt[0], worstAt[1], ts * 0.9, 0, Math.PI * 2);
      ctx.stroke();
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
    // Someone on a road: slid towards their next tile, kept to the left, facing the next tile minus this one,
    // else this one minus the last, else no way at all.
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
      // keep to the left of the road, as in Malaysia
      return { x: X(x0 + (x1 - x0) * f) + uy * ts * 0.2, y: Y(y0 + (y1 - y0) * f) - ux * ts * 0.2, ux, uy };
    };
    // traffic-only residents (no AI, no mood): small grey cars along their heading, under everyone else
    const width = agents ? (frame?.steps[si]?.length ?? 0) : 0;
    ctx.fillStyle = token('--car');
    for (let i = n; i < width; i++) {
      const p0 = posAt(i, si);
      if (p0 === null || p0 < 0) continue;
      const c = onRoad(i, p0);
      ctx.save();
      ctx.translate(c.x, c.y);
      ctx.rotate(Math.atan2(c.uy, c.ux));
      roundRect(ctx, -ts * 0.23, -ts * 0.13, ts * 0.46, ts * 0.26, ts * 0.06);
      ctx.fill();
      ctx.restore();
    }
    // residents on a road: white dots with an arrow the way they are going; nobody indoors is drawn
    const r = ts * 0.3;
    const lw = Math.max(1.3, ts * 0.07);
    for (let i = 0; i < n; i++) {
      const id = agents![i].agent_id;
      const p0 = posAt(i, si);
      if (p0 === null) continue;
      if (p0 < 0) {
        const at = centre(-1 - p0);
        if (at) list.push({ id, x: at[0], y: at[1], road: false, place: -1 - p0 });
        continue;
      }
      const c = onRoad(i, p0);
      ctx.beginPath();
      ctx.arc(c.x, c.y, r, 0, Math.PI * 2);
      ctx.fillStyle = '#fff';
      ctx.fill();
      ctx.lineWidth = lw;
      ctx.strokeStyle = C.ink;
      ctx.stroke();
      if (c.ux || c.uy) {
        const b = r + lw / 2;
        const half = ts * 0.13;
        ctx.beginPath();
        ctx.moveTo(c.x + c.ux * (b + ts * 0.22), c.y + c.uy * (b + ts * 0.22));
        ctx.lineTo(c.x + c.ux * b - c.uy * half, c.y + c.uy * b + c.ux * half);
        ctx.lineTo(c.x + c.ux * b + c.uy * half, c.y + c.uy * b - c.ux * half);
        ctx.closePath();
        ctx.fillStyle = C.ink;
        ctx.fill();
      }
      list.push({ id, x: c.x, y: c.y, road: true });
    }
    drawn.current = list;

    // the selected resident: their route this quarter-day, and a ring while they are out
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
          ctx.strokeStyle = C.action;
          ctx.lineWidth = Math.max(1.5, ts * 0.09);
          ctx.setLineDash([ts * 0.12, ts * 0.2]);
          ctx.lineCap = 'round';
          ctx.beginPath();
          pts.forEach((q, k) => (k ? ctx.lineTo(X(q[0]), Y(q[1])) : ctx.moveTo(X(q[0]), Y(q[1]))));
          ctx.stroke();
          ctx.restore();
        }
      }
      const d = list.find((o) => o.id === selected && o.road);
      if (d) {
        const rad = ts * 0.66;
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
    // the picked resident's words, pinned to their home (or to where they are, before homes are known)
    let pin: [number, number] | null = null;
    if (callout) {
      const home = homes?.get(callout.agentId);
      const here = list.find((o) => o.id === callout.agentId);
      pin = home !== undefined ? centre(home) : here ? [here.x, here.y] : null;
    }
    // a pinned quote takes the worst home's label (the ring stays) so the two never collide
    // above the ring, or under it when that would cover a sign
    if (worstAt && worst && !pin)
      signLabel(ctx, worst.label, worstAt[0] - ts * 0.9, Math.max(4, worstAt[1] - ts * 0.9 - 28), size.w, signs, worstAt[1] + ts * 0.9 + 6);
    if (callout && pin) {
      ctx.save();
      ctx.beginPath();
      ctx.arc(pin[0], pin[1], ts * 0.5, 0, Math.PI * 2);
      ctx.lineWidth = 3.5;
      ctx.strokeStyle = '#fff';
      ctx.stroke();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = C.action;
      ctx.stroke();
      ctx.restore();
      drawCallout(ctx, pin, callout.tick === null ? `Resident ${callout.agentId}` : `Resident ${callout.agentId} · ${tickLabel(callout.tick)}`, callout.quote, { left: insets.left, w: size.w, h: size.h });
      canvas.dataset.callout = String(callout.agentId);
    } else delete canvas.dataset.callout;
  }, [map, disruptions, tick, step, frame, agents, homes, selected, worst, callout, insets, numbered, size, places, heat, hover, open]);

  // Residents first: the nearest dot on a road. Else the building under the pointer.
  const pickAt = (e: ReactMouseEvent): { dot: number | null; place: Place | null } => {
    const b = canvasRef.current!.getBoundingClientRect();
    const mx = e.clientX - b.left;
    const my = e.clientY - b.top;
    let best: Drawn | null = null;
    let bd = Math.max(10, view.current.ts * 0.7);
    for (const d of drawn.current) {
      const dd = Math.hypot(d.x - mx, d.y - my);
      if (d.road && dd < bd) {
        bd = dd;
        best = d;
      }
    }
    if (best) return { dot: best.id, place: null };
    const tile = tileAtPoint(map, view.current, mx, my);
    return { dot: null, place: (tile === null ? undefined : atTile.get(tile)) ?? null };
  };

  // a new map or no residents loaded closes the card
  useEffect(() => {
    if (open !== null && (!agents || !places.has(open))) setOpen(null);
  }, [open, agents, places]);
  // focus moves into the card when it opens
  useLayoutEffect(() => {
    if (open !== null) (cardRef.current?.querySelector<HTMLElement>('button') ?? cardRef.current)?.focus();
  }, [open]);
  const close = () => {
    setOpen(null);
    canvasRef.current?.focus();
  };
  // Escape closes an open card first, wherever focus is; the page's own Escape skips prevented events
  useEffect(() => {
    if (open === null) return;
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return;
      e.preventDefault();
      setOpen(null);
      canvasRef.current?.focus();
    };
    document.addEventListener('keydown', key, true);
    return () => document.removeEventListener('keydown', key, true);
  }, [open]);

  const card = () => {
    const place = places.get(open!)!;
    const v = view.current;
    const x = place.building % map.width;
    const y = Math.floor(place.building / map.width);
    const right = v.ox + (x + 1) * v.ts + 10;
    const left = right + CARD_W > size.w ? v.ox + x * v.ts - CARD_W - 10 : right;
    const top = Math.max(8, Math.min(size.h - 120, v.oy + y * v.ts - 12));
    const home = place.kind === 'home';
    const folk = (agents ?? [])
      .filter((a) => (home ? homes?.get(a.agent_id) === place.place_id : drawn.current.some((d) => d.id === a.agent_id && d.place === place.place_id)))
      .sort((a, b) => b.burden - a.burden);
    const street = streetNear(map, place.building);
    return (
      <div
        ref={cardRef}
        className="placecard"
        role="dialog"
        aria-label={`${place.name ?? KIND_NAME[place.kind]}, ${KIND_NAME[place.kind].toLowerCase()}`}
        tabIndex={-1}
        style={{ left, top, width: CARD_W }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault();
            close();
          }
        }}
      >
        <b>{place.name ?? KIND_NAME[place.kind]}</b>
        <span className="sub parts">
          {[place.name ? KIND_NAME[place.kind] : null, street].filter(Boolean).map((s) => (
            <span key={s}>{s}</span>
          ))}
        </span>
        {place.kind !== 'park' && (
          <>
            <span className="sub">{home ? 'Lives here' : 'Inside now'}</span>
            {folk.length === 0 ? (
              <span className="sub">Nobody</span>
            ) : (
              <ul>
                {folk.map((a) => (
                  <li key={a.agent_id}>
                    <button type="button" onClick={() => onPick?.(a.agent_id)}>
                      <span className="dot" style={{ background: upsetColour(a.burden) }} />
                      <span>Resident {a.agent_id}</span>
                      <span className="num">{Math.round(a.burden * 10)} of 10</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    );
  };

  return (
    <>
      <canvas
        ref={canvasRef}
        className="mapcanvas"
        role="img"
        aria-label={label}
        tabIndex={-1}
        style={{ cursor: tip || hover !== null ? 'pointer' : 'default' }}
        onMouseMove={(e) => {
          if (!onPick || !agents || size.w === 0) return;
          const { dot, place } = pickAt(e);
          setHover(dot === null && place ? place.place_id : null);
          if (dot === null) return setTip(null);
          const a = agents.find((x) => x.agent_id === dot);
          setTip({ x: e.clientX, y: e.clientY, text: `Resident ${dot}`, sub: `upset ${Math.round((a?.burden ?? 0) * 10)} of 10` });
        }}
        onMouseLeave={() => {
          setTip(null);
          setHover(null);
        }}
        onClick={(e) => {
          if (!onPick || !agents || size.w === 0) return;
          const { dot, place } = pickAt(e);
          if (dot !== null) {
            setOpen(null);
            onPick(dot);
          } else setOpen(place && place.place_id !== open ? place.place_id : null);
        }}
      />
      {open !== null && places.has(open) && card()}
      {tip && (
        <div className="tip" style={{ left: tip.x + 14, top: tip.y - 46 }}>
          {tip.text}
          <span>{tip.sub}</span>
          <span>on the move</span>
        </div>
      )}
    </>
  );
}
