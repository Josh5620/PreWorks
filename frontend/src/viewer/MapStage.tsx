import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { isNight, KIND_LABELS, TILE_ROAD, tickLabel, type AgentState, type CityMap, type Place, type ConfigDisruption, type Frame } from '../api';
import { upsetColour } from '../lib/colour';
import { disruptionTitle, streetNear } from '../lib/names';
import { areaTiles, disruptionAt, isActive, placeAtTile, placesById, signTiles, xyOf } from '../lib/geometry';
import { moversAt } from '../lib/movers';
import { streetsToName } from '../lib/streetLabels';
import { NO_WEBGL_TEXT, NoWebGL, TownScene, type Insets, type SignState } from '../lib/town3d';
import { homeUpsetOf, streetHeat } from '../lib/upset';
import Callouts, { withGutters, type CalloutItem } from '../ui/Callouts';

export type { Insets };

const KIND_NAME = { home: 'Home', work: 'Workplace', shop: 'Shop', civic: 'Public building', park: 'Park' } as const;
const CARD_W = 232;
const NO_MOVERS: ReturnType<typeof moversAt>['movers'] = [];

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
  /** The heat view: steps everyone lost per road tile since day 1 ('loading' while the days load); null shows the
   *  normal view. Residents, cars, signs and labels other than street and place names are hidden, the town dimmed. */
  heat?: Map<number, number> | 'loading' | null;
  label: string;
}

function stateOf(d: ConfigDisruption, tick: number): SignState {
  return isActive(d, tick) ? 'on' : tick < d.start_tick ? 'soon' : 'ended';
}

/** The town in 3D: roads heated by time lost, homes coloured by upset, signs, moving residents and labels at the edges. */
export default function MapStage(props: Props) {
  const { map, disruptions, tick, step, frame, agents, homes, selected, worst, callout, insets, numbered, onPick, label, heat: heatTotal = null } = props;
  const hostRef = useRef<HTMLDivElement>(null);
  const [scene, setScene] = useState<TownScene | null>(null);
  const [noGL, setNoGL] = useState(false);
  const [hover, setHover] = useState<number | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  // the road tile under the pointer, whose street is named
  const [pointer, setPointer] = useState<number | null>(null);
  const press = useRef<[number, number] | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<{ x: number; y: number; text: string; sub: string } | null>(null);
  const places = useMemo(() => placesById(map), [map]);
  const atTile = useMemo(() => placeAtTile(map), [map]);
  // the watched quarter-day's time lost per road tile; nothing at night
  const heat = useMemo(() => (isNight(tick) ? undefined : streetHeat(frame, agents?.length ?? 0)), [tick, frame, agents?.length]);
  const mv = useMemo(() => moversAt(map, frame, agents, step), [map, frame, agents, step]);
  const movers = heatTotal ? NO_MOVERS : mv.movers;
  const worstTile = worst ? (places.get(worst.placeId)?.building ?? null) : null;
  // the picked resident's words are pinned to their home, or to where they are before homes are known
  const pinTile = useMemo(() => {
    if (!callout) return null;
    const at = homes?.get(callout.agentId) ?? mv.indoors.get(callout.agentId);
    if (at !== undefined) return places.get(at)?.building ?? null;
    const m = mv.movers.find((o) => !o.car && o.id === callout.agentId);
    return m ? Math.floor(m.gy) * map.width + Math.floor(m.gx) : null;
  }, [callout, homes, places, mv, map]);

  // one scene per mounted map, its insets widened to the gutters so the label columns sit beside the town
  useEffect(() => {
    let s: TownScene;
    try {
      s = new TownScene(hostRef.current!, { insets: withGutters(insets) });
    } catch (e) {
      if (!(e instanceof NoWebGL)) throw e;
      setNoGL(true);
      return;
    }
    s.canvas.className = 'mapcanvas';
    s.canvas.tabIndex = -1;
    s.canvas.setAttribute('role', 'img');
    s.onGone = setNoGL;
    setScene(s);
    return () => {
      setScene(null);
      s.dispose();
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => scene?.setMap(map), [scene, map]);
  // the room round the town follows the page (the tool rows can grow after mount); a moved camera is left alone
  const { top, right, bottom, left } = insets;
  useEffect(() => scene?.setInsets(withGutters({ top, right, bottom, left })), [scene, top, right, bottom, left]);
  useEffect(() => scene?.canvas.setAttribute('aria-label', label), [scene, label]);
  useEffect(() => scene?.setMovers(movers, selected), [scene, movers, selected]);
  useEffect(() => {
    const id = open ?? hover;
    scene?.setRaised(id === null ? null : (places.get(id)?.building ?? null));
  }, [scene, open, hover, places]);
  useEffect(() => {
    if (scene) scene.canvas.style.cursor = tip || hover !== null ? 'pointer' : 'default';
  }, [scene, tip, hover]);

  useEffect(() => {
    if (!scene) return;
    if (heatTotal) {
      const total = heatTotal === 'loading' ? new Map<number, number>() : heatTotal;
      scene.setOverlays({ heat: total, heatMax: Math.max(1, ...total.values()), dim: true });
      delete scene.canvas.dataset.callout;
      return;
    }
    // the selected resident's route this quarter-day
    const route: number[] = [];
    const i = selected === null ? -1 : (agents ?? []).findIndex((a) => a.agent_id === selected);
    if (i >= 0 && frame)
      for (let k = 0; k < 60; k++) {
        const q = frame.steps[k]?.[i];
        if (q !== undefined && q >= 0) route.push(q);
      }
    const rings: { tile: number; style: 'worst' | 'pin' }[] = [];
    if (worstTile !== null) rings.push({ tile: worstTile, style: 'worst' });
    if (pinTile !== null) rings.push({ tile: pinTile, style: 'pin' });
    scene.setOverlays({
      homeUpset: homeUpsetOf(agents ?? [], homes ?? new Map()),
      heat,
      areas: disruptions.filter((d) => isActive(d, tick)).flatMap((d) => areaTiles(map, d, places)),
      signs: disruptions.map((d) => ({ tiles: signTiles(d, places), kind: d.kind, state: stateOf(d, tick) })),
      route,
      rings,
      night: isNight(tick),
    });
    if (callout && pinTile !== null) scene.canvas.dataset.callout = String(callout.agentId);
    else delete scene.canvas.dataset.callout;
  }, [scene, map, places, disruptions, tick, frame, agents, homes, selected, heat, heatTotal, worstTile, pinTile, callout]);

  // labels down the map's edges: signs once their disruption starts (muted once it ends), the most upset home (unless a
  // quote shows), the quote, street names, and the name of the place pointed at or opened
  const items = useMemo((): CalloutItem[] => {
    if (!scene) return [];
    const spot = (tile: number, h?: number) => () => {
      const [x, y] = xyOf(map, tile);
      return scene.screenOf(x + 0.5, y + 0.5, h ?? scene.topOf(tile));
    };
    const out: CalloutItem[] = [];
    const shown = heatTotal ? [] : disruptions.filter((d) => stateOf(d, tick) !== 'soon');
    disruptions.forEach((d, i) => {
      const at = disruptionAt(map, d);
      if (!at || !shown.includes(d)) return;
      const title = disruptionTitle(map, d);
      out.push({
        id: `d${i}`,
        tone: stateOf(d, tick) === 'ended' ? 'ended' : 'sign',
        title: numbered ? `${i + 1}. ${KIND_LABELS[d.kind]}` : KIND_LABELS[d.kind],
        sub: title === KIND_LABELS[d.kind] ? undefined : title,
        anchor: spot(at[1] * map.width + at[0], d.kind === 'construction' ? undefined : 0.3),
      });
    });
    if (!heatTotal && worst && worstTile !== null && pinTile === null) out.push({ id: 'worst', tone: 'worst', title: worst.label, anchor: spot(worstTile) });
    if (!heatTotal && callout && pinTile !== null)
      out.push({
        id: 'quote',
        tone: 'action',
        title: callout.tick === null ? `Resident ${callout.agentId}` : `Resident ${callout.agentId} · ${tickLabel(callout.tick)}`,
        body: callout.quote ?? undefined,
        anchor: spot(pinTile),
      });
    for (const s of streetsToName(map, shown.flatMap((d) => d.tiles ?? []), pointer))
      out.push({ id: `s:${s.name}`, tone: 'ink', title: s.name, anchor: spot(s.tile, 0) });
    const pl = places.get(open ?? hover ?? -1);
    if (pl?.name) out.push({ id: `p:${pl.place_id}`, tone: 'ink', title: pl.name, anchor: spot(pl.building) });
    return out;
  }, [scene, map, places, disruptions, tick, numbered, worst, worstTile, callout, pinTile, pointer, open, hover, heatTotal]);

  // Residents first: the nearest one on a road (never a car, whose ids are made up). Else the building under the pointer.
  const pickAt = (e: { clientX: number; clientY: number }): { dot: number | null; place: Place | null; tile: number | null } => {
    const b = hostRef.current!.getBoundingClientRect();
    const mx = e.clientX - b.left;
    const my = e.clientY - b.top;
    let best: number | null = null;
    let bd = Math.max(10, scene!.tilePx() * 0.7);
    for (const m of movers) {
      const p = m.car ? null : scene!.screenOf(m.gx, m.gy);
      const dd = p ? Math.hypot(p[0] - mx, p[1] - my) : Infinity;
      if (dd < bd) {
        bd = dd;
        best = m.id;
      }
    }
    if (best !== null) return { dot: best, place: null, tile: null };
    const tile = scene!.pickTile(e.clientX, e.clientY);
    return { dot: null, place: (tile === null ? undefined : atTile.get(tile)) ?? null, tile };
  };

  /** The card's spot beside a building's projected top, flipped left when it would run off the map. */
  const cardAt = (tile: number) => {
    const host = hostRef.current!;
    const [x, y] = xyOf(map, tile);
    const p = scene?.screenOf(x + 0.5, y + 0.5, scene.topOf(tile)) ?? [host.clientWidth / 2, host.clientHeight / 2];
    const half = (scene?.tilePx() ?? 0) / 2;
    const right = p[0] + half + 10;
    return {
      left: right + CARD_W > host.clientWidth ? p[0] - half - CARD_W - 10 : right,
      top: Math.max(8, Math.min(host.clientHeight - 120, p[1] - half - 12)),
    };
  };
  // the card follows its building while the camera turns or the window resizes
  useEffect(() => {
    const tile = open === null ? undefined : places.get(open)?.building;
    if (!scene || tile === undefined) return;
    return scene.onFrame(() => {
      const el = cardRef.current;
      if (!el) return;
      const { left, top } = cardAt(tile);
      el.style.left = `${left}px`;
      el.style.top = `${top}px`;
    });
  });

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
    scene?.canvas.focus();
  };
  // Escape closes an open card first, wherever focus is; the page's own Escape skips prevented events
  useEffect(() => {
    if (open === null) return;
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return;
      e.preventDefault();
      setOpen(null);
      scene?.canvas.focus();
    };
    document.addEventListener('keydown', key, true);
    return () => document.removeEventListener('keydown', key, true);
  }, [open, scene]);

  const card = () => {
    const place = places.get(open!)!;
    const home = place.kind === 'home';
    const folk = (agents ?? [])
      .filter((a) => (home ? homes?.get(a.agent_id) === place.place_id : mv.indoors.get(a.agent_id) === place.place_id))
      .sort((a, b) => b.burden - a.burden);
    const street = streetNear(map, place.building);
    return (
      <div
        ref={cardRef}
        className="placecard"
        role="dialog"
        aria-label={`${place.name ?? KIND_NAME[place.kind]}, ${KIND_NAME[place.kind].toLowerCase()}`}
        tabIndex={-1}
        style={{ ...cardAt(place.building), width: CARD_W }}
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
      <div
        ref={hostRef}
        className="maphost"
        onPointerDown={(e) => (press.current = [e.clientX, e.clientY])}
        onPointerMove={(e) => {
          // nothing is pointed at while a button is held: that is a camera drag
          if (!onPick || !agents || !scene || e.buttons) return;
          const { dot, place, tile } = pickAt(e);
          setHover(dot === null && place ? place.place_id : null);
          if (dot === null) {
            setPointer(tile !== null && map.tiles[tile] === TILE_ROAD ? tile : null);
            return setTip(null);
          }
          const a = agents.find((x) => x.agent_id === dot);
          setTip({ x: e.clientX, y: e.clientY, text: `Resident ${dot}`, sub: `upset ${Math.round((a?.burden ?? 0) * 10)} of 10` });
        }}
        onPointerLeave={() => {
          setTip(null);
          setHover(null);
          setPointer(null);
        }}
        onClick={(e) => {
          // a press that moved 4 px or more was a camera drag, not a click
          const p = press.current;
          if (!onPick || !agents || !scene || !p || Math.hypot(e.clientX - p[0], e.clientY - p[1]) >= 4) return;
          const { dot, place } = pickAt(e);
          if (dot !== null) {
            setOpen(null);
            onPick(dot);
          } else setOpen(place && place.place_id !== open ? place.place_id : null);
        }}
      >
        {noGL && (
          <p className="hintsign bad" style={{ margin: `${insets.top}px auto 0` }}>
            {NO_WEBGL_TEXT}
          </p>
        )}
      </div>
      {/* the labels keep clear of the map's foot and top */}
      {!noGL && (
        <div className="maphost" style={{ bottom: insets.bottom, pointerEvents: 'none' }}>
          <Callouts items={items} scene={scene} top={insets.top} />
        </div>
      )}
      {open !== null && places.has(open) && card()}
      {tip && (
        <div className="tip map" style={{ left: tip.x + 14, top: tip.y - 46 }}>
          {tip.text}
          <span>{tip.sub}</span>
          <span>on the move</span>
        </div>
      )}
    </>
  );
}
