// The data layers drawn on the 3D town: heat, disruption areas and signs, Report streets, the selected route, rings and
// the editor's squares, box and ghosts. Rebuilt whole on each setOverlays; the scene applies the home tints.
import * as THREE from 'three';
import type { CityMap, DisruptionKind, MapEdit } from '../../api';
import { stepColour, token } from '../colour';
import type { SignState } from '../draw';
import { xyOf } from '../geometry';
import { heatStep, upsetStep } from '../upset';
import { buildingParts, DIRS, isRoadAt, PARTS, shapeFor, type Geo, type Shape } from './buildings';
import { PALETTE as P } from './palette';

export type { SignState };
export interface SignMark {
  tiles: number[];
  kind: DisruptionKind;
  state: SignState;
}
export type Square = { tile: number; style: 'ok' | 'bad' | 'cursor' | 'line-ok' | 'line-bad' };
export interface Overlays {
  homeUpset?: Map<number, number>; // placeId -> burden 0..1; walls tint by upsetStep (3A), roof 0.82× darker
  heat?: Map<number, number>; // road tile -> count, stepped by heatStep; --heat with opacity per step
  areas?: number[]; // tiles tinted --reach, translucent
  signs?: SignMark[]; // 3D objects; 'soon' at 0.5 opacity, 'ended' recoloured --ended
  streets?: { tiles: number[]; colour: string }[]; // Report: road tiles painted in a colour
  route?: number[]; // dashed --map-action line through tile centres
  rings?: { tile: number; style: 'worst' | 'pin' }[]; // worst: dashed ink; pin: --map-action with white outer
  selectedBox?: number[]; // editor: dashed --reach box round these tiles
  squares?: Square[]; // editor targets
  ghosts?: { tile: number; kind: MapEdit['kind'] }[]; // see-through buildings while painting
  night?: boolean; // a 12% --map-ink wash over the town and overlays, as the 2D map's
}

/** The night wash's renderOrder. It is transparent, so it draws after everything opaque; residents and cars must be
 *  transparent too with a higher renderOrder to stay above it, as in 2D where they were drawn after the wash. */
export const WASH_ORDER = 1000;
const WHITE = 0xf4f4f4; // barrier stripes and posts, as in the mockup
const HEAT_OPACITY = [0, 0.2, 0.34, 0.5];

const _m = new THREE.Matrix4();
const _v = new THREE.Vector3();
const _q = new THREE.Quaternion();
const _s = new THREE.Vector3();
const Y = new THREE.Vector3(0, 1, 0);

/** Upset homes as tile -> [wall, roof] colour. */
export function homeTints(map: CityMap, upset: Map<number, number> | undefined, shapes: Map<number, Shape>): Map<number, [number, number]> {
  const out = new Map<number, [number, number]>();
  if (!upset) return out;
  for (const p of map.places) {
    const u = upset.get(p.place_id);
    const step = u === undefined ? 0 : upsetStep(u);
    if (!step || shapes.get(p.building)?.kind !== 'home') continue;
    const c = new THREE.Color(stepColour(step));
    out.set(p.building, [c.getHex(), c.multiplyScalar(0.82).getHex()]);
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
    if (m.material) [m.material].flat().forEach((x) => done.add(x));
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
  if (o.heat)
    for (const step of [1, 2, 3])
      flat([...o.heat].filter(([, n]) => heatStep(n) === step).map(([t]) => t), flatMat('--heat', HEAT_OPACITY[step]), 1, 0.04);
  for (const s of o.streets ?? []) flat(s.tiles, flatMat(s.colour, 0.85), 1, 0.042);
  if (o.areas) flat(o.areas, flatMat('--reach', 0.28), 1, 0.045);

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
  const cone = () => (coneGeo ??= new THREE.ConeGeometry(0.06, 0.16, 12));
  for (const sg of o.signs ?? []) {
    const op = sg.state === 'soon' ? 0.5 : 1;
    const paint = (name: string) => litMat(token(sg.state === 'ended' ? '--ended' : name), op);
    const white = litMat(WHITE, op);
    for (const t of sg.tiles.filter(ok)) {
      const [x, z] = at(t);
      const [gx, gy] = xyOf(map, t);
      const B = new THREE.Group();
      B.position.set(x, 0, z);
      g.add(B);
      if (sg.kind === 'construction') {
        // a low fence round the lot, and two cones on the road in front
        const [fx, fz] = DIRS.find(([dx, dy]) => isRoadAt(map, gx + dx, gy + dy)) ?? [0, 1];
        for (const [px, pz, sx, sz] of [[0, -0.47, 0.94, 0.02], [0, 0.47, 0.94, 0.02], [-0.47, 0, 0.02, 0.94], [0.47, 0, 0.02, 0.94]])
          mesh(B, geos.box, paint('--orange'), sx, 0.05, sz, px, 0.09, pz);
        for (const [px, pz] of [[-0.47, -0.47], [0.47, -0.47], [-0.47, 0.47], [0.47, 0.47]]) mesh(B, geos.box, white, 0.03, 0.12, 0.03, px, 0.06, pz);
        for (const side of [-0.22, 0.22]) mesh(B, cone(), paint('--orange'), 1, 1, 1, fx * 0.66 + fz * side, 0.11, fz * 0.66 + fx * side);
      } else {
        // a red and white barrier across the road, with three cones
        B.rotation.y = isRoadAt(map, gx - 1, gy) || isRoadAt(map, gx + 1, gy) ? 0 : Math.PI / 2;
        for (let n = 0; n < 5; n++) mesh(B, geos.box, n % 2 ? white : paint('--red'), 0.07, 0.12, 0.16, 0, 0.22, -0.32 + n * 0.16);
        for (const pz of [-0.36, 0.36]) mesh(B, geos.box, white, 0.04, 0.26, 0.04, 0, 0.13, pz);
        for (const [px, pz] of [[-0.3, -0.2], [-0.3, 0.2], [0.3, 0]]) mesh(B, cone(), paint('--orange'), 1, 1, 1, px, 0.11, pz);
      }
    }
  }
  if (o.night) {
    // a full-view quad in clip space, so it covers the canvas at any camera angle or zoom; blended in sRGB like the 2D wash
    const ink = new THREE.Color(token('--map-ink')).convertLinearToSRGB();
    const wash = new THREE.Mesh(
      new THREE.PlaneGeometry(2, 2),
      new THREE.ShaderMaterial({
        uniforms: { ink: { value: ink } },
        vertexShader: 'void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }',
        fragmentShader: 'uniform vec3 ink; void main() { gl_FragColor = vec4(ink, 0.12); }',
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
