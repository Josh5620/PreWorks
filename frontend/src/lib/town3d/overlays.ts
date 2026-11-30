// The data layers drawn on the 3D town: heat, disruption areas and signs, Report streets, the selected route, rings and
// the editor's squares, box and ghosts. Rebuilt whole on each setOverlays; the scene applies the home tints.
import * as THREE from 'three';
import type { CityMap, DisruptionKind, MapEdit } from '../../api';
import { stepColour, token } from '../colour';
import { xyOf } from '../geometry';
import { heatStep, scaledHeatStep, upsetStep } from '../upset';
import { buildingParts, DIRS, isRoadAt, PARTS, shapeFor, type Geo, type Shape } from './buildings';
import { PALETTE as P } from './palette';

export type SignState = 'soon' | 'on' | 'ended';
export interface SignMark {
  tiles: number[];
  kind: DisruptionKind;
  state: SignState;
}
export type Square = { tile: number; style: 'ok' | 'bad' | 'cursor' | 'line-ok' | 'line-bad' };
export interface Overlays {
  homeUpset?: Map<number, number>; // placeId -> burden 0..1; walls tint by upsetStep (3A), roof 0.82× darker
  heat?: Map<number, number>; // road tile -> count, stepped by heatStep; --heat criss-cross with opacity per step
  heatMax?: number; // the heat view: steps in thirds of this count (the busiest road) instead of heatStep
  areas?: number[]; // tiles tinted --reach, translucent
  signs?: SignMark[]; // 3D objects; 'soon' at 0.5 opacity, 'ended' recoloured --ended
  streets?: { tiles: number[]; colour: string }[]; // Report: road tiles painted in a colour
  route?: number[]; // dashed --map-action line through tile centres
  rings?: { tile: number; style: 'worst' | 'pin' }[]; // worst: dashed ink; pin: --map-action with white outer
  selectedBox?: number[]; // editor: dashed --reach box round these tiles
  squares?: Square[]; // editor targets
  ghosts?: { tile: number; kind: MapEdit['kind'] }[]; // see-through buildings while painting
  night?: boolean; // a 12% --map-ink wash over the town and overlays, as the 2D map's
  dim?: boolean; // the heat view: a 60% wash, with the heat drawn over it
}

/** The night wash's renderOrder. It is transparent, so it draws after everything opaque; residents and cars must be
 *  transparent too with a higher renderOrder to stay above it, as in 2D where they were drawn after the wash. */
export const WASH_ORDER = 1000;
const WHITE = 0xf4f4f4; // barrier stripes and posts, as in the mockup
const HEAT_OPACITY = [0, 0.38, 0.58, 0.78];
/** Street heat lies under a disruption's area in the normal view; in the heat view it draws over the dim wash. */
export const heatRenderOrder = (o: Overlays) => (o.heatMax === undefined ? 0 : WASH_ORDER + 1);
/** The heat view's steps: amber, orange, red, so the busiest roads glow on the dimmed town. */
const HEAT_VIEW = ['', '--u2', '--u3', '--red'];

/** A tint crossed with bold diagonal hatching, `cells` crosses across a tile: a disruption's reach (2, bold) or street
 *  heat (3, finer, so the two read apart where they overlap). */
function hatch(colour: string, cells = 2, line = 7): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const g = c.getContext('2d')!;
  g.fillStyle = colour;
  g.globalAlpha = 0.3;
  g.fillRect(0, 0, 64, 64);
  g.globalAlpha = 0.95;
  g.strokeStyle = colour;
  g.lineWidth = line;
  g.beginPath();
  for (const k of [-64, 0, 64]) {
    g.moveTo(k, 0);
    g.lineTo(k + 64, 64);
    g.moveTo(k + 64, 0);
    g.lineTo(k, 64);
  }
  g.stroke();
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(cells, cells);
  t.anisotropy = 4;
  return t;
}

export type Tint = [wall: number, roof: number, plot: number];

const _m = new THREE.Matrix4();
const _v = new THREE.Vector3();
const _q = new THREE.Quaternion();
const _s = new THREE.Vector3();
const Y = new THREE.Vector3(0, 1, 0);

/** Upset homes as tile -> [wall, roof, plot] colour. The plot carries the full colour so the home reads among clay roofs. */
export function homeTints(map: CityMap, upset: Map<number, number> | undefined, shapes: Map<number, Shape>): Map<number, Tint> {
  const out = new Map<number, Tint>();
  if (!upset) return out;
  for (const p of map.places) {
    const u = upset.get(p.place_id);
    const step = u === undefined ? 0 : upsetStep(u);
    if (!step || shapes.get(p.building)?.kind !== 'home') continue;
    const c = new THREE.Color(stepColour(step));
    out.set(p.building, [c.getHex(), c.clone().multiplyScalar(0.82).getHex(), c.getHex()]);
  }
  return out;
}

/** Free an overlay group's GPU objects, keeping the scene's shared geometries. */
export function disposeOverlays(g: THREE.Object3D, keep: Record<Geo, THREE.BufferGeometry>): void {
  const shared = new Set<THREE.BufferGeometry>(Object.values(keep));
  const done = new Set<{ dispose(): void }>();
  g.traverse((o) => {
    const m = o as THREE.Mesh;
    if (m.geometry && !shared.has(m.geometry)) done.add(m.geometry);
    if (m.material)
      [m.material].flat().forEach((x) => {
        done.add(x);
        const tex = (x as THREE.MeshBasicMaterial).map;
        if (tex) done.add(tex);
      });
    if (o instanceof THREE.InstancedMesh) done.add(o);
  });
  done.forEach((x) => x.dispose());
}

export function buildOverlays(o: Overlays, map: CityMap, geos: Record<Geo, THREE.BufferGeometry>): THREE.Group {
  const g = new THREE.Group();
  const W = map.width;
  const H = map.height;
  const ok = (t: number) => Number.isInteger(t) && t >= 0 && t < map.tiles.length;
  const at = (t: number): [number, number] => {
    const [x, y] = xyOf(map, t);
    return [x + 0.5 - W / 2, y + 0.5 - H / 2];
  };
  const mats = new Map<string, THREE.Material>();
  /** An unlit colour; a CSS colour or a --token. */
  const flatMat = (c: string, opacity = 1) => {
    const col = c.startsWith('--') ? token(c) : c;
    const k = `b${col}/${opacity}`;
    if (!mats.has(k)) mats.set(k, new THREE.MeshBasicMaterial({ color: col, transparent: opacity < 1, opacity, depthWrite: opacity === 1 }));
    return mats.get(k)!;
  };
  const litMat = (c: string | number, opacity = 1) => {
    const k = `s${c}/${opacity}`;
    if (!mats.has(k))
      mats.set(k, new THREE.MeshStandardMaterial({ color: c, roughness: 0.92, metalness: 0, transparent: opacity < 1, opacity, depthWrite: opacity === 1 }));
    return mats.get(k)!;
  };
  /** Many boxes in one draw call: [x, y, z, sx, sy, sz, rotY]. */
  const boxes = (list: number[][], mat: THREE.Material) => {
    if (!list.length) return;
    const m = new THREE.InstancedMesh(geos.box, mat, list.length);
    list.forEach(([x, y, z, sx, sy, sz, r = 0], i) => m.setMatrixAt(i, _m.compose(_v.set(x, y, z), _q.setFromAxisAngle(Y, r), _s.set(sx, sy, sz))));
    g.add(m);
    return m;
  };
  /** Thin squares lying on the tiles. */
  const flat = (tiles: number[], mat: THREE.Material, size: number, y: number) =>
    boxes(tiles.filter(ok).map((t) => [at(t)[0], y, at(t)[1], size, 0.004, size]), mat);
  /** A band w wide along world points [x, z] at height y; dashed when dash is [on, off]. */
  const strip = (pts: [number, number][], mat: THREE.Material, w: number, y: number, dash?: [number, number]) => {
    const out: number[][] = [];
    let d = 0;
    for (let i = 1; i < pts.length; i++) {
      const [ax, az] = pts[i - 1];
      const len = Math.hypot(pts[i][0] - ax, pts[i][1] - az);
      if (!len) continue;
      const ux = (pts[i][0] - ax) / len;
      const uz = (pts[i][1] - az) / len;
      const piece = (s0: number, s1: number) => out.push([ax + (ux * (s0 + s1)) / 2, y, az + (uz * (s0 + s1)) / 2, s1 - s0, 0.006, w, Math.atan2(-uz, ux)]);
      if (!dash) piece(-w / 2, len + w / 2); // overlap at the corners
      else
        for (let s = Math.floor(d / (dash[0] + dash[1])) * (dash[0] + dash[1]); s < d + len; s += dash[0] + dash[1]) {
          const s0 = Math.max(s, d);
          const s1 = Math.min(s + dash[0], d + len);
          if (s1 > s0) piece(s0 - d, s1 - d);
        }
      d += len;
    }
    boxes(out, mat);
  };
  const rect = (x0: number, z0: number, x1: number, z1: number): [number, number][] => [[x0, z0], [x1, z0], [x1, z1], [x0, z1], [x0, z0]];
  const circle = (t: number, r: number): [number, number][] => {
    const [x, z] = at(t);
    return Array.from({ length: 49 }, (_, k) => [x + r * Math.cos((k / 48) * Math.PI * 2), z + r * Math.sin((k / 48) * Math.PI * 2)]);
  };
  /** A mesh placed by its parent's frame. */
  const mesh = (parent: THREE.Object3D, geo: THREE.BufferGeometry, mat: THREE.Material, sx: number, sy: number, sz: number, x: number, y: number, z: number, r = 0, shadow = true) => {
    const m = new THREE.Mesh(geo, mat);
    m.scale.set(sx, sy, sz);
    m.position.set(x, y, z);
    m.rotation.y = r;
    m.castShadow = shadow;
    m.receiveShadow = true;
    parent.add(m);
  };

  // ground layers, lowest first
  if (o.heat) {
    const { heatMax } = o;
    const stepOf = (n: number) => (heatMax === undefined ? heatStep(n) : scaledHeatStep(n, heatMax));
    for (const step of [1, 2, 3]) {
      const view = heatMax !== undefined;
      const mat = new THREE.MeshBasicMaterial({
        map: view ? hatch(token(HEAT_VIEW[step]), 3, 8) : hatch(token('--heat'), 3, 6),
        transparent: true,
        opacity: view ? 1 : Math.min(1, HEAT_OPACITY[step] * 1.25),
        depthWrite: false,
      });
      const m = flat([...o.heat].filter(([, n]) => stepOf(n) === step).map(([t]) => t), mat, 1, 0.04);
      if (m) m.renderOrder = heatRenderOrder(o);
      else {
        mat.map!.dispose();
        mat.dispose();
      }
    }
  }
  for (const s of o.streets ?? []) flat(s.tiles, flatMat(s.colour, 0.85), 1, 0.042);
  if (o.areas?.length) flat(o.areas, new THREE.MeshBasicMaterial({ map: hatch(token('--reach')), transparent: true, depthWrite: false }), 1, 0.045);

  // the selected resident's route
  const route = (o.route ?? []).filter(ok).filter((t, i, a) => t !== a[i - 1]);
  if (route.length > 1) strip(route.map(at), flatMat('--map-action'), 0.09, 0.05, [0.16, 0.14]);

  for (const r of o.rings ?? []) {
    if (!ok(r.tile)) continue;
    if (r.style === 'worst') strip(circle(r.tile, 0.9), flatMat('--map-ink'), 0.06, 0.06, [0.22, 0.16]);
    else {
      strip(circle(r.tile, 0.5), flatMat('#ffffff'), 0.16, 0.06);
      strip(circle(r.tile, 0.5), flatMat('--map-action'), 0.08, 0.062);
    }
  }

  // editor marks
  const box = (o.selectedBox ?? []).filter(ok).map(at);
  if (box.length) {
    const xs = box.map((p) => p[0]);
    const zs = box.map((p) => p[1]);
    const pad = 0.5 + 0.3;
    strip(rect(Math.min(...xs) - pad, Math.min(...zs) - pad, Math.max(...xs) + pad, Math.max(...zs) + pad), flatMat('--reach'), 0.06, 0.07, [0.2, 0.15]);
  }
  for (const q of o.squares ?? []) {
    if (!ok(q.tile)) continue;
    const [x, z] = at(q.tile);
    const edge = (h: number, mat: THREE.Material, w: number, dash?: [number, number]) => strip(rect(x - h, z - h, x + h, z + h), mat, w, 0.07, dash);
    if (q.style === 'ok') {
      flat([q.tile], flatMat('--reach', 0.3), 0.98, 0.06);
      edge(0.47, flatMat('--reach'), 0.05);
    } else if (q.style === 'bad') {
      flat([q.tile], flatMat('--map-ink-3', 0.18), 0.98, 0.06);
      edge(0.47, flatMat('--map-ink-3'), 0.05, [0.1, 0.07]);
    } else if (q.style === 'cursor') edge(0.54, flatMat('--reach'), 0.07);
    else flat([q.tile], flatMat(q.style === 'line-ok' ? '--reach' : '--ended', 0.55), 0.4, 0.06);
  }

  // see-through buildings while painting
  for (const gh of o.ghosts ?? []) {
    if (!ok(gh.tile)) continue;
    const [x, z] = at(gh.tile);
    const ghost = (c: number) => litMat(c, 0.55);
    if (gh.kind === 'road') mesh(g, geos.box, ghost(P.road), 1, 0.03, 1, x, 0.02, z, 0, false);
    else if (gh.kind === 'empty') mesh(g, geos.box, ghost(P.ground), 1, 0.03, 1, x, 0.02, z, 0, false);
    else
      buildingParts(shapeFor(map, gh.tile, gh.kind), gh.tile, (pt, c, sx, sy, sz, ox, oy, oz, r) =>
        mesh(g, geos[PARTS[pt].geo], ghost(c), sx, sy, sz, x + ox, oy, z + oz, r, false),
      );
  }

  // disruption signs
  let coneGeo: THREE.ConeGeometry | undefined;
  let lampGeo: THREE.SphereGeometry | undefined;
  const cone = () => (coneGeo ??= new THREE.ConeGeometry(0.075, 0.22, 14));
  const lampBall = () => (lampGeo ??= new THREE.SphereGeometry(0.045, 14, 10));
  /** A glowing warning lamp: it reads from across the room. */
  const lampMat = (c: string, op: number) => {
    const k = `l${c}/${op}`;
    if (!mats.has(k))
      mats.set(k, new THREE.MeshStandardMaterial({ color: c, emissive: c, emissiveIntensity: 0.9, roughness: 0.4, transparent: op < 1, opacity: op, depthWrite: op === 1 }));
    return mats.get(k)!;
  };
  for (const sg of o.signs ?? []) {
    const op = sg.state === 'soon' ? 0.5 : 1;
    const ended = sg.state === 'ended';
    const paint = (name: string) => litMat(token(ended ? '--ended' : name), op);
    const white = litMat(WHITE, op);
    const lamp = (parent: THREE.Object3D, px: number, py: number, pz: number) =>
      ended ? mesh(parent, lampBall(), paint('--ended'), 1, 1, 1, px, py, pz) : mesh(parent, lampBall(), lampMat(token('--yellow'), op), 1, 1, 1, px, py, pz, 0, false);
    /** An orange cone with a white reflective band. */
    const trafficCone = (parent: THREE.Object3D, px: number, pz: number) => {
      mesh(parent, cone(), paint('--orange'), 1, 1, 1, px, 0.11, pz);
      mesh(parent, geos.box, white, 0.07, 0.025, 0.07, px, 0.12, pz, Math.PI / 4, false);
    };
    for (const t of sg.tiles.filter(ok)) {
      const [x, z] = at(t);
      const [gx, gy] = xyOf(map, t);
      const B = new THREE.Group();
      B.position.set(x, 0, z);
      g.add(B);
      if (sg.kind === 'construction') {
        // striped hoarding round the lot with lamps on the corners, a small tower crane, and cones on the road in front
        const [fx, fz] = DIRS.find(([dx, dy]) => isRoadAt(map, gx + dx, gy + dy)) ?? [0, 1];
        for (let k = 0; k < 4; k++) {
          const s = -0.42 + k * 0.28;
          const stripe = k % 2 ? white : paint('--orange');
          mesh(B, geos.box, stripe, 0.28, 0.14, 0.03, s + 0.14, 0.1, -0.47);
          mesh(B, geos.box, stripe, 0.28, 0.14, 0.03, s + 0.14, 0.1, 0.47);
          mesh(B, geos.box, stripe, 0.03, 0.14, 0.28, -0.47, 0.1, s + 0.14);
          mesh(B, geos.box, stripe, 0.03, 0.14, 0.28, 0.47, 0.1, s + 0.14);
        }
        for (const [px, pz] of [[-0.47, -0.47], [0.47, -0.47], [-0.47, 0.47], [0.47, 0.47]]) {
          mesh(B, geos.box, white, 0.04, 0.2, 0.04, px, 0.1, pz);
          lamp(B, px, 0.24, pz);
        }
        const crane = paint('--yellow');
        // a tower crane at the back of the lot, taller than the tallest office so it always shows
        const mx = -0.25 * fx || -0.25;
        const mz = -0.25 * fz || -0.25;
        const top = 2;
        mesh(B, geos.box, crane, 0.07, top, 0.07, mx, top / 2, mz); // mast
        mesh(B, geos.box, crane, 0.95, 0.06, 0.06, mx + 0.22, top, mz, Math.PI / 4); // jib
        mesh(B, geos.box, paint('--map-ink-3'), 0.14, 0.1, 0.12, mx - 0.14, top - 0.03, mz + 0.14, Math.PI / 4); // counterweight
        lamp(B, mx, top + 0.07, mz);
        for (const side of [-0.22, 0.22]) trafficCone(B, fx * 0.68 + fz * side, fz * 0.68 + fx * side);
      } else {
        // a tall red and white barrier across the road on posts, warning lamps on top, cones in front and behind
        B.rotation.y = isRoadAt(map, gx - 1, gy) || isRoadAt(map, gx + 1, gy) ? 0 : Math.PI / 2;
        for (let n = 0; n < 6; n++) mesh(B, geos.box, n % 2 ? white : paint('--red'), 0.08, 0.17, 0.15, 0, 0.27, -0.375 + n * 0.15);
        for (const pz of [-0.42, 0.42]) {
          mesh(B, geos.box, white, 0.05, 0.36, 0.05, 0, 0.18, pz);
          lamp(B, 0, 0.4, pz);
        }
        for (const [px, pz] of [[-0.3, -0.25], [-0.3, 0.25], [0.3, -0.25], [0.3, 0.25]]) trafficCone(B, px, pz);
      }
    }
  }
  if (o.night || o.dim) {
    // a full-view quad in clip space, so it covers the canvas at any camera angle or zoom; blended in sRGB like the 2D wash
    const ink = new THREE.Color(token('--map-ink')).convertLinearToSRGB();
    const wash = new THREE.Mesh(
      new THREE.PlaneGeometry(2, 2),
      new THREE.ShaderMaterial({
        uniforms: { ink: { value: ink } },
        vertexShader: 'void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }',
        fragmentShader: `uniform vec3 ink; void main() { gl_FragColor = vec4(ink, ${o.dim ? '0.6' : '0.12'}); }`,
        transparent: true,
        depthTest: false,
        depthWrite: false,
      }),
    );
    wash.frustumCulled = false;
    wash.renderOrder = WASH_ORDER;
    wash.raycast = () => {}; // never picked
    g.add(wash);
  }
  return g;
}
