import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { KIND_LABELS, TILE_ROAD, type CityMap, type MapEdit } from '../api';
import { areaTiles, disruptionAt, placeAtTile, placesById, signTiles, tilesOf, xyOf } from '../lib/geometry';
import { disruptionTitle } from '../lib/names';
import { streetsToName } from '../lib/streetLabels';
import { NO_WEBGL_TEXT, NoWebGL, TownScene, type Insets, type Square } from '../lib/town3d';
import Callouts, { withGutters, type CalloutItem } from '../ui/Callouts';
import type { BuildKind } from './brush';
import type { DraftDisruption } from './draft';

export const EDIT_CHOICES: { value: MapEdit['kind']; label: string }[] = [
  { value: 'home', label: 'Home' },
  { value: 'shop', label: 'Shop' },
  { value: 'work', label: 'Work' },
  { value: 'civic', label: 'Civic' },
  { value: 'park', label: 'Park' },
  { value: 'road', label: 'Road' },
  { value: 'empty', label: 'Empty' },
];

const PICK_W = 150;

interface Props {
  map: CityMap;
  /** The street plan and building mix: while it stays the same, a new map is the same town edited and keeps the view. */
  plan: string;
  list: DraftDisruption[];
  /** Whether a click places something (a tool is picked, or a disruption is being moved). */
  placing: boolean;
  /** A closure's first tile while its end is being picked. */
  pending: number | null;
  selected: number | null;
  insets: Insets;
  /** Why a click on this tile would be refused, or null. */
  why: (tile: number) => string | null;
  /** The closure line from `pending` to this tile, and whether it is allowed. */
  preview: (tile: number) => { tiles: number[]; ok: boolean } | null;
  onAct: (tile: number) => void;
  /** The map editor is the tool in use: tiles outline on hover and one click lifts a block. */
  editing: boolean;
  /** The block lifted for editing, with its picker open beside it. */
  lifted: number | null;
  onPick: (kind: MapEdit['kind']) => void;
  onClosePicker: () => void;
  /** The keyboard cursor moved onto this tile. */
  onCursor: (tile: number) => void;
  label: string;
  describedBy: string;
  /** The build tool held, if any: a click or a drag paints tiles with it. */
  brush: BuildKind | null;
  /** Why painting this tile would be refused, with the stroke so far counted as done; null if allowed. */
  brushWhy: (tile: number, stroke: ReadonlyMap<number, BuildKind>) => string | null;
  /** A finished stroke: the tiles it painted, in order. */
  onStroke: (tiles: number[]) => void;
}

const NONE: ReadonlyMap<number, BuildKind> = new Map();

/** The New run map: the town in 3D, placed disruptions, and squares showing where the next click or stroke would go. */
export default function EditorMap(p: Props) {
  const { map } = p;
  const hostRef = useRef<HTMLDivElement>(null);
  const pickerRef = useRef<HTMLDivElement>(null);
  const [scene, setScene] = useState<TownScene | null>(null);
  const [noGL, setNoGL] = useState(false);
  const [hover, setHover] = useState<number | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  // the keyboard is in use on the map: its cursor, not the pointer, is the target (a mouse click focuses the map too)
  const [focused, setFocused] = useState(false);
  // the brush stroke being drawn (state, to draw it) and where the pointer was last sampled (a ref, for the handlers)
  const [stroke, setStroke] = useState<ReadonlyMap<number, BuildKind> | null>(null);
  const strokeRef = useRef<{ tiles: Map<number, BuildKind>; at: [number, number] } | null>(null);
  const press = useRef<[number, number] | null>(null);
  const places = useMemo(() => placesById(map), [map]);
  const byTile = useMemo(() => placeAtTile(map), [map]);

  // one scene per mounted map, framed between the label gutters and under the tool row
  useEffect(() => {
    let s: TownScene;
    const { insets } = p;
    try {
      s = new TownScene(hostRef.current!, { insets: withGutters(insets) });
    } catch (e) {
      if (!(e instanceof NoWebGL)) throw e;
      setNoGL(true);
      return;
    }
    s.canvas.className = 'mapcanvas';
    s.canvas.tabIndex = 0;
    s.canvas.setAttribute('role', 'application');
    s.onGone = setNoGL;
    setScene(s);
    return () => {
      setScene(null);
      s.dispose();
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // an edit keeps the camera where it is, so the next stroke lands where it is aimed; a new plan is fitted
  const shownPlan = useRef<string | null>(null);
  useEffect(() => {
    if (!scene) return;
    scene.setMap(map, { keepView: shownPlan.current === p.plan });
    shownPlan.current = p.plan;
  }, [scene, map]); // eslint-disable-line react-hooks/exhaustive-deps
  // the room round the town follows the page (the tool rows can grow after mount); a moved camera is left alone
  const { top, right, bottom, left } = p.insets;
  useEffect(() => scene?.setInsets(withGutters({ top, right, bottom, left })), [scene, top, right, bottom, left]);
  useEffect(() => {
    scene?.canvas.setAttribute('aria-label', p.label);
    scene?.canvas.setAttribute('aria-describedby', p.describedBy);
  }, [scene, p.label, p.describedBy]);
  useEffect(() => scene?.setDragMode(p.brush || p.placing ? 'tool' : 'look'), [scene, p.brush, p.placing]);
  useEffect(() => scene?.setRaised(p.lifted), [scene, p.lifted]);
  useEffect(() => {
    if (p.lifted !== null) pickerRef.current?.querySelector('button')?.focus();
  }, [p.lifted]);
  // the keyboard cursor stays put through edits; only a different town sends it back to the middle
  useEffect(() => setCursor(null), [map.width, map.height, p.plan]);
  /** Throw the stroke being drawn away: nothing is applied and its ghosts go. */
  const drop = () => {
    strokeRef.current = null;
    setStroke(null);
  };
  // a stroke never outlives its tool, and the window losing focus mid-drag drops it
  useEffect(drop, [p.brush]);
  useEffect(() => {
    window.addEventListener('blur', drop);
    return () => window.removeEventListener('blur', drop);
  }, []);

  const target = focused && cursor !== null ? cursor : hover;
  const refused = target === null ? null : p.brush ? p.brushWhy(target, stroke ?? NONE) : p.placing ? p.why(target) : null;

  // Rebuilt only when what is drawn changes (the tile under the pointer, the stroke...), never on a plain pointer move.
  useEffect(() => {
    if (!scene) return;
    const squares: Square[] = [];
    const ghosts: { tile: number; kind: BuildKind }[] = [];
    // a painted tile: a magenta square, with the see-through building on it (roads and empty ground show the square only)
    const ghost = (tile: number, kind: BuildKind) => {
      squares.push({ tile, style: 'ok' });
      if (kind !== 'road' && kind !== 'empty') ghosts.push({ tile, kind });
    };
    // the closure being drawn: its line, magenta if allowed, grey if not
    if (p.pending !== null && target !== null) {
      const line = p.preview(target);
      for (const t of line?.tiles ?? []) squares.push({ tile: t, style: line!.ok ? 'line-ok' : 'line-bad' });
    }
    if (p.pending !== null) squares.push({ tile: p.pending, style: 'ok' });
    for (const [t, kind] of stroke ?? NONE) ghost(t, kind);
    if (target !== null && !stroke?.has(target)) {
      if (p.brush) {
        if (refused) squares.push({ tile: target, style: 'bad' });
        else ghost(target, p.brush);
      } else if (p.placing) squares.push({ tile: target, style: refused ? 'bad' : 'ok' });
      else if (p.editing && target !== p.lifted) squares.push({ tile: target, style: 'ok' });
    }
    if (focused && cursor !== null) squares.push({ tile: cursor, style: 'cursor' });
    const sel = p.selected === null ? undefined : p.list[p.selected];
    scene.setOverlays({
      areas: p.list.flatMap((d) => areaTiles(map, d, places)),
      signs: p.list.map((d) => ({ tiles: signTiles(d, places), kind: d.kind, state: 'on' })),
      selectedBox: sel ? tilesOf(sel, places) : undefined,
      squares,
      ghosts,
    });
  }, [scene, map, places, p.list, p.selected, p.pending, p.preview, p.placing, p.editing, p.lifted, p.brush, stroke, target, refused, focused, cursor]);

  // labels down the edges: every sign, numbered, the streets they are on, and the street under the pointer
  const items = useMemo((): CalloutItem[] => {
    if (!scene) return [];
    const spot = (tile: number, h?: number) => () => {
      const [x, y] = xyOf(map, tile);
      return scene.screenOf(x + 0.5, y + 0.5, h ?? scene.topOf(tile));
    };
    const out: CalloutItem[] = [];
    p.list.forEach((d, i) => {
      const at = disruptionAt(map, d);
      if (!at) return;
      const title = disruptionTitle(map, d);
      out.push({
        id: `d${d.key}`,
        tone: 'sign',
        title: `${i + 1}. ${KIND_LABELS[d.kind]}`,
        sub: title === KIND_LABELS[d.kind] ? undefined : title,
        anchor: spot(at[1] * map.width + at[0], d.kind === 'construction' ? undefined : 0.3),
      });
    });
    const road = hover !== null && map.tiles[hover] === TILE_ROAD ? hover : null;
    for (const s of streetsToName(map, p.list.flatMap((d) => d.tiles), road))
      out.push({ id: `s:${s.name}`, tone: 'ink', title: s.name, anchor: spot(s.tile, 0) });
    return out;
  }, [scene, map, p.list, hover]);

  /** Add the tiles the pointer crossed since the last sample, sampled finely enough to skip none; refused ones are left out. */
  const paintTo = (x: number, y: number) => {
    const s = strokeRef.current;
    if (!s || !scene || !p.brush) return;
    const [x0, y0] = s.at;
    const n = Math.max(1, Math.ceil(Math.hypot(x - x0, y - y0) / Math.max(4, scene.tilePx() / 3)));
    const size = s.tiles.size;
    for (let k = 1; k <= n; k++) {
      const t = scene.pickTile(x0 + ((x - x0) * k) / n, y0 + ((y - y0) * k) / n);
      if (t !== null && !s.tiles.has(t) && !p.brushWhy(t, s.tiles)) s.tiles.set(t, p.brush);
    }
    s.at = [x, y];
    if (s.tiles.size !== size) setStroke(new Map(s.tiles));
  };

  const onDown = (e: PointerEvent) => {
    press.current = [e.clientX, e.clientY];
    if (!p.brush || e.button !== 0 || !scene) return;
    // a left press with a build tool starts a stroke; the press itself is its first sample
    const s = { tiles: new Map<number, BuildKind>(), at: [e.clientX, e.clientY] as [number, number] };
    const t = scene.pickTile(e.clientX, e.clientY);
    if (t !== null && !p.brushWhy(t, NONE)) s.tiles.set(t, p.brush);
    strokeRef.current = s;
    setStroke(new Map(s.tiles));
  };
  /** Only a real release of the primary button applies the stroke. */
  const onUp = (e: PointerEvent) => {
    const s = strokeRef.current;
    drop();
    if (s && e.button === 0 && s.tiles.size) p.onStroke([...s.tiles.keys()]);
  };
  const onMove = (e: PointerEvent) => {
    if (!scene) return;
    setFocused(false);
    // a stroke whose button is no longer down (its release was never seen) is dropped, not applied
    if (strokeRef.current && !(e.buttons & 1)) drop();
    if (strokeRef.current) paintTo(e.clientX, e.clientY);
    // a held button without a stroke is a camera drag: nothing is pointed at
    else if (e.buttons) return setTip(null);
    const t = scene.pickTile(e.clientX, e.clientY);
    setHover(t);
    const painted = t !== null && !!strokeRef.current?.tiles.has(t);
    const why = t === null || painted ? null : p.brush ? p.brushWhy(t, strokeRef.current?.tiles ?? NONE) : p.placing ? p.why(t) : null;
    setTip(why ? { x: e.clientX, y: e.clientY, text: why } : null);
  };

  const onKey = (e: KeyboardEvent) => {
    const mv = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, number[]>)[e.key];
    const here = cursor ?? Math.floor(map.height / 2) * map.width + Math.floor(map.width / 2);
    if (mv || e.key === 'Enter' || e.key === ' ') setFocused(true);
    if (mv) {
      e.preventDefault();
      const n = e.shiftKey ? 5 : 1;
      const [x, y] = xyOf(map, here);
      const nx = Math.max(0, Math.min(map.width - 1, x + mv[0] * n));
      const ny = Math.max(0, Math.min(map.height - 1, y + mv[1] * n));
      const t = ny * map.width + nx;
      setCursor(t);
      p.onCursor(t);
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      setCursor(here);
      // with a build tool held, Enter paints the cursor's tile; the hint line already says why when it can't
      if (!p.brush) p.onAct(here);
      else if (!p.brushWhy(here, NONE)) p.onStroke([here]);
    }
  };

  /** The picker's spot beside the lifted block's projected top, flipped left when it would run off the map. */
  const pickAt = (tile: number) => {
    const w = hostRef.current?.clientWidth ?? 0;
    const h = hostRef.current?.clientHeight ?? 0;
    const [x, y] = xyOf(map, tile);
    const pt = scene?.screenOf(x + 0.5, y + 0.5, scene.topOf(tile)) ?? [w / 2, h / 2];
    const half = (scene?.tilePx() ?? 0) / 2;
    const right = pt[0] + half + 10;
    return {
      left: right + PICK_W > w ? pt[0] - half - PICK_W - 10 : right,
      top: Math.max(8, Math.min(h - 280, pt[1] - half - 12)),
    };
  };
  // the picker follows its block while it rises, the camera turns or the window resizes
  useEffect(() => {
    const tile = p.lifted;
    if (!scene || tile === null) return;
    return scene.onFrame(() => {
      const el = pickerRef.current;
      if (!el) return;
      const { left, top } = pickAt(tile);
      el.style.left = `${left}px`;
      el.style.top = `${top}px`;
    });
  });

  const picker = () => {
    const here = byTile.get(p.lifted!)?.kind ?? (map.tiles[p.lifted!] === TILE_ROAD ? 'road' : 'empty');
    const close = () => {
      p.onClosePicker();
      scene?.canvas.focus();
    };
    return (
      <div
        ref={pickerRef}
        className="editpick"
        role="group"
        aria-label="Change this tile to"
        style={{ ...pickAt(p.lifted!), width: PICK_W }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault();
            close();
          }
        }}
      >
        {EDIT_CHOICES.map((c) => (
          <button key={c.value} type="button" aria-pressed={here === c.value} onClick={() => p.onPick(c.value)}>
            {c.label}
          </button>
        ))}
      </div>
    );
  };

  const over = hover === null ? -1 : p.list.findIndex((d) => tilesOf(d, places).includes(hover));
  const cursorStyle =
    hover === null ? 'default' : p.brush || p.placing ? (tip ? 'not-allowed' : 'crosshair') : p.editing || over >= 0 ? 'pointer' : 'default';
  useEffect(() => {
    if (scene) scene.canvas.style.cursor = cursorStyle;
  }, [scene, cursorStyle]);

  return (
    <>
      {/* the canvas is the scene's own; its keys, focus and pointer events bubble up to this host */}
      <div
        ref={hostRef}
        className="maphost"
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={drop}
        onLostPointerCapture={drop}
        onPointerLeave={() => {
          setHover(null);
          setTip(null);
        }}
        onClick={(e) => {
          // a build tool paints on press and release instead; a press that moved 4 px or more was a camera drag
          const at = press.current;
          if (p.brush || !scene || !at || Math.hypot(e.clientX - at[0], e.clientY - at[1]) >= 4) return;
          const t = scene.pickTile(e.clientX, e.clientY);
          if (t !== null) p.onAct(t);
        }}
        onFocus={() => {
          setFocused(!!scene?.canvas.matches(':focus-visible'));
          if (cursor === null) setCursor(Math.floor(map.height / 2) * map.width + Math.floor(map.width / 2));
        }}
        onBlur={() => setFocused(false)}
        onKeyDown={onKey}
      >
        {noGL && (
          <p className="hintsign bad" style={{ margin: `${p.insets.top}px auto 0` }}>
            {NO_WEBGL_TEXT}
          </p>
        )}
      </div>
      {/* the labels keep clear of the map's foot and the tool rows */}
      {!noGL && (
        <div className="maphost" style={{ bottom: p.insets.bottom, pointerEvents: 'none' }}>
          <Callouts items={items} scene={scene} top={p.insets.top} />
        </div>
      )}
      {p.lifted !== null && picker()}
      {tip && (
        <div className="tip wide map" style={{ left: Math.min(window.innerWidth - 360, tip.x + 14), top: tip.y + 16 }}>
          Can’t place here
          <span>{tip.text}</span>
        </div>
      )}
    </>
  );
}
