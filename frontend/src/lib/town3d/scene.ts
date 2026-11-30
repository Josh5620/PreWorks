// The 3D town: buildings drawn as instanced parts, an orbit camera fitted to the map, and tile picking.
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { CityMap } from '../../api';
import { xyOf } from '../geometry';
import type { Insets } from '../town';
import { DIRS, FLOOR_H, isRoadAt, rnd, shapeOf, topOfShape, type Shape } from './buildings';
import { PALETTE as P } from './palette';

export type DragMode = 'look' | 'tool';

export class NoWebGL extends Error {
  constructor() {
    super('This computer could not start 3D drawing (WebGL).');
    this.name = 'NoWebGL';
  }
}

const AZIMUTH = Math.PI / 4;
const POLAR = 0.96;
const LIFT = 0.28;
const CAM_DIST = 100;

type Geo = 'box' | 'roof' | 'dome' | 'crown' | 'trunk';
/** One InstancedMesh per part. pick: the part belongs to its tile's building when picking. */
const PARTS = {
  lot: { geo: 'box', cast: false, pick: true },
  'wall-home': { geo: 'box', cast: true, pick: true },
  'wall-work': { geo: 'box', cast: true, pick: true },
  'wall-shop': { geo: 'box', cast: true, pick: true },
  'wall-civic': { geo: 'box', cast: true, pick: true },
  hip: { geo: 'roof', cast: true, pick: true },
  slab: { geo: 'box', cast: true, pick: true },
  band: { geo: 'box', cast: false, pick: true },
  awning: { geo: 'box', cast: true, pick: true },
  dome: { geo: 'dome', cast: true, pick: true },
  pad: { geo: 'box', cast: false, pick: true },
  trunk: { geo: 'trunk', cast: true, pick: true },
  crown: { geo: 'crown', cast: true, pick: true },
  road: { geo: 'box', cast: false, pick: false },
  dash: { geo: 'box', cast: false, pick: false },
} satisfies Record<string, { geo: Geo; cast: boolean; pick: boolean }>;
type Part = keyof typeof PARTS;

/** One drawn part: its instance slot, its matrix and colour, and its tile (-1: street trees, roads). */
interface Piece {
  part: Part;
  tile: number;
  m: THREE.Matrix4;
  c: number;
  mesh?: THREE.InstancedMesh;
  i?: number;
}

const HIDDEN = new THREE.Matrix4().makeScale(0, 0, 0);
const _q = new THREE.Quaternion();
const _v = new THREE.Vector3();
const _s = new THREE.Vector3();
const _c = new THREE.Color();
const Y = new THREE.Vector3(0, 1, 0);

export class TownScene {
  readonly canvas: HTMLCanvasElement;
  /** Dev builds only: for forcing a context loss from the console. */
  __debugRenderer?: THREE.WebGLRenderer;

  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 500);
  private controls: OrbitControls;
  private sun = new THREE.DirectionalLight(0xffffff, 2.2);
  private geos: Record<Geo, THREE.BufferGeometry>;
  private mats: Record<Part, THREE.MeshStandardMaterial>;
  private ground: THREE.Mesh;
  private town = new THREE.Group();
  private raycaster = new THREE.Raycaster();
  private observer: ResizeObserver;
  private insets: Insets;

  private map: CityMap | null = null;
  private shapes = new Map<number, Shape>();
  private pieces = new Map<number, Piece[]>();
  private pickable: THREE.Object3D[] = [];
  private raised: number | null = null;
  private lifted = new Map<number, THREE.Group>();
  private frames = new Set<() => void>();
  private base = 1; // px per world unit at zoom 1
  private moved = false;
  private dirty = true;
  private last = 0;

  constructor(
    private host: HTMLElement,
    opts: { insets?: Insets } = {},
  ) {
    try {
      this.renderer = new THREE.WebGLRenderer({ antialias: true });
    } catch {
      throw new NoWebGL();
    }
    this.insets = opts.insets ?? { top: 0, right: 0, bottom: 0, left: 0 };
    const r = this.renderer;
    r.setPixelRatio(Math.min(devicePixelRatio, 2));
    r.shadowMap.enabled = true;
    r.shadowMap.type = THREE.PCFShadowMap; // three 0.187 dropped PCFSoftShadowMap and falls back to this (soft-filtered) one
    this.canvas = r.domElement;
    this.canvas.style.display = 'block';
    host.prepend(this.canvas);
    if (import.meta.env.DEV) this.__debugRenderer = r;

    this.geos = {
      box: new THREE.BoxGeometry(1, 1, 1),
      roof: new THREE.CylinderGeometry(0, 0.5, 1, 4, 1).rotateY(Math.PI / 4).scale(Math.SQRT2, 1, Math.SQRT2),
      dome: new THREE.SphereGeometry(0.5, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2),
      crown: new THREE.IcosahedronGeometry(0.5, 1),
      trunk: new THREE.CylinderGeometry(0.5, 0.5, 1, 6),
    };
    this.mats = Object.fromEntries(
      (Object.keys(PARTS) as Part[]).map((p) => [p, new THREE.MeshStandardMaterial({ roughness: 0.92, metalness: 0, flatShading: p === 'crown' })]),
    ) as Record<Part, THREE.MeshStandardMaterial>;

    const s = this.scene;
    s.background = new THREE.Color(P.bg);
    s.add(new THREE.HemisphereLight(0xffffff, 0xcfd8c8, 1.5));
    this.sun.position.set(-8, 18, 7).setLength(60);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.normalBias = 0.02;
    Object.assign(this.sun.shadow.camera, { near: 1, far: 140 });
    this.ground = new THREE.Mesh(this.geos.box, new THREE.MeshStandardMaterial({ color: P.ground, roughness: 0.92, metalness: 0 }));
    this.ground.position.y = -0.05;
    this.ground.receiveShadow = true;
    s.add(this.sun, this.ground, this.town);

    this.controls = new OrbitControls(this.camera, this.canvas);
    Object.assign(this.controls, { enableDamping: true, screenSpacePanning: true, minZoom: 0.6, maxZoom: 5, minPolarAngle: 0.15, maxPolarAngle: 1.3 });
    this.controls.addEventListener('change', this.invalidate);
    this.controls.addEventListener('start', this.onStart);
    this.setDragMode('look');

    this.canvas.addEventListener('webglcontextlost', this.onLost);
    this.canvas.addEventListener('webglcontextrestored', this.onRestored);
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(host);
    this.resize();
    r.setAnimationLoop(this.tick);
  }

  /** Ask for a redraw on the next frame. */
  invalidate = () => {
    this.dirty = true;
  };

  setMap(map: CityMap): void {
    const prev = this.map;
    this.map = map;
    this.build();
    // A new town (or an untouched view) is fitted again; edits to the same town keep the camera.
    if (!prev || prev.width !== map.width || prev.height !== map.height || !this.moved) this.resetView();
  }

  setDragMode(m: DragMode): void {
    this.controls.mouseButtons =
      m === 'look'
        ? { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }
        : { LEFT: null, MIDDLE: THREE.MOUSE.PAN, RIGHT: THREE.MOUSE.ROTATE };
  }

  setRaised(tile: number | null): void {
    if (tile === this.raised) return;
    this.raised = tile;
    if (tile !== null && !this.lifted.has(tile)) this.lift(tile, 0);
    this.invalidate();
  }

  resetView(): void {
    this.moved = false;
    const { base, target } = this.fit();
    this.base = base;
    this.frustum();
    this.controls.target.copy(target);
    this.camera.position.copy(target).add(_v.setFromSphericalCoords(CAM_DIST, POLAR, AZIMUTH));
    this.camera.zoom = 1;
    this.camera.updateProjectionMatrix();
    this.camera.lookAt(target);
    this.controls.update();
    this.invalidate();
  }

  pickTile(clientX: number, clientY: number): number | null {
    const map = this.map;
    if (!map) return null;
    const r = this.canvas.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    this.camera.updateMatrixWorld();
    this.scene.updateMatrixWorld(); // a just-lifted or still-easing building has not been rendered yet
    this.raycaster.setFromCamera(new THREE.Vector2(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1), this.camera);
    for (const h of this.raycaster.intersectObjects([...this.pickable, ...this.lifted.values()], true)) {
      const tile = h.instanceId !== undefined ? (h.object.userData.tiles as number[])[h.instanceId] : (h.object.userData.tile as number | undefined);
      if (tile !== undefined && tile >= 0) return tile;
    }
    const at = this.raycaster.ray.intersectPlane(new THREE.Plane(Y, 0), _v);
    if (!at) return null;
    const x = Math.floor(at.x + map.width / 2);
    const y = Math.floor(at.z + map.height / 2);
    return x >= 0 && y >= 0 && x < map.width && y < map.height ? y * map.width + x : null;
  }

  screenOf(gx: number, gy: number, height = 0): [number, number] | null {
    const map = this.map;
    const w = this.host.clientWidth;
    const h = this.host.clientHeight;
    if (!map || !w || !h) return null;
    this.camera.updateMatrixWorld();
    const p = _v.set(gx - map.width / 2, height, gy - map.height / 2).project(this.camera);
    const x = ((p.x + 1) / 2) * w;
    const y = ((1 - p.y) / 2) * h;
    return x >= 0 && y >= 0 && x <= w && y <= h ? [x, y] : null;
  }

  topOf(tile: number): number {
    const s = this.shapes.get(tile);
    return s ? topOfShape(s) + (this.lifted.get(tile)?.position.y ?? 0) : 0;
  }

  tilePx(): number {
    return this.base * this.camera.zoom;
  }

  townPoint(tile: number): [number, number] | null {
    if (!this.map) return null;
    const [x, y] = xyOf(this.map, tile);
    const cx = x + 0.5;
    const cy = y + 0.5;
    const s = this.shapes.get(tile);
    const pts: [number, number, number][] = [];
    if (s) {
      const lift = this.lifted.get(tile)?.position.y ?? 0;
      const top = lift + (s.kind === 'park' ? s.h : s.h + s.roof);
      const mid = lift + s.h / 2;
      const hw = s.w / 2;
      pts.push([cx, cy, top], [cx + hw, cy, mid], [cx - hw, cy, mid], [cx, cy + hw, mid], [cx, cy - hw, mid]);
    }
    pts.push([cx, cy, 0]);
    const r = this.canvas.getBoundingClientRect();
    for (const [gx, gy, hh] of pts) {
      const p = this.screenOf(gx, gy, hh);
      if (p && this.pickTile(r.left + p[0], r.top + p[1]) === tile) return p;
    }
    return null;
  }

  onFrame(cb: () => void): () => void {
    this.frames.add(cb);
    return () => this.frames.delete(cb);
  }

  dispose(): void {
    this.renderer.setAnimationLoop(null);
    this.observer.disconnect();
    this.controls.dispose();
    this.canvas.removeEventListener('webglcontextlost', this.onLost);
    this.canvas.removeEventListener('webglcontextrestored', this.onRestored);
    this.clear();
    Object.values(this.geos).forEach((g) => g.dispose());
    Object.values(this.mats).forEach((m) => m.dispose());
    (this.ground.material as THREE.Material).dispose();
    this.sun.shadow.dispose();
    this.frames.clear();
    this.renderer.dispose();
    this.renderer.forceContextLoss(); // free the context now; browsers allow only a few at once
    this.canvas.remove();
  }

  // ---- internals ----

  private tick = (now: number) => {
    const dt = Math.min(0.05, (now - (this.last || now)) / 1000);
    this.last = now;
    this.controls.update(); // damping; fires 'change' while moving
    for (const [t, g] of this.lifted) {
      const want = t === this.raised ? LIFT : 0;
      if (g.position.y === want) {
        if (want === 0) this.drop(t);
        continue;
      }
      const y = g.position.y + (want - g.position.y) * Math.min(1, dt * 12);
      g.position.y = Math.abs(want - y) < 1e-3 ? want : y;
      this.dirty = true;
    }
    if (!this.dirty) return;
    this.dirty = false;
    this.renderer.render(this.scene, this.camera);
    this.frames.forEach((cb) => cb());
  };

  private onStart = () => {
    this.moved = true;
  };

  private onLost = (e: Event) => e.preventDefault();

  private onRestored = () => {
    if (this.map) this.build(false);
    this.invalidate();
  };

  /** Size the canvas to the host; refit while the person has not moved the camera. */
  private resize() {
    const w = this.host.clientWidth;
    const h = this.host.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    if (this.map && !this.moved) return this.resetView();
    if (this.map) this.base = this.fit().base;
    this.frustum();
    this.invalidate();
  }

  private frustum() {
    const w = this.host.clientWidth / 2 / this.base;
    const h = this.host.clientHeight / 2 / this.base;
    Object.assign(this.camera, { left: -w, right: w, top: h, bottom: -h });
    this.camera.updateProjectionMatrix();
  }

  /** Scale (px per unit) and orbit target that fit the whole map inside the insets at the default angle. */
  private fit(): { base: number; target: THREE.Vector3 } {
    const map = this.map!;
    const back = new THREE.Vector3().setFromSphericalCoords(1, POLAR, AZIMUTH);
    const right = Y.clone().cross(back).normalize();
    const up = back.clone().cross(right);
    const high = Math.max(0.5, ...[...this.shapes.values()].map(topOfShape));
    let [u0, u1, v0, v1] = [Infinity, -Infinity, Infinity, -Infinity];
    for (const x of [-map.width / 2, map.width / 2])
      for (const z of [-map.height / 2, map.height / 2])
        for (const y of [0, high]) {
          _v.set(x, y, z);
          const u = _v.dot(right);
          const v = _v.dot(up);
          [u0, u1, v0, v1] = [Math.min(u0, u), Math.max(u1, u), Math.min(v0, v), Math.max(v1, v)];
        }
    const { top, right: ri, bottom, left } = this.insets;
    const aw = Math.max(1, this.host.clientWidth - left - ri);
    const ah = Math.max(1, this.host.clientHeight - top - bottom);
    const base = Math.min(aw / (u1 - u0), ah / (v1 - v0));
    // Put the map's middle at the middle of the free area, then slide along the view onto the ground.
    const target = right
      .multiplyScalar((u0 + u1) / 2 - (left - ri) / 2 / base)
      .add(up.multiplyScalar((v0 + v1) / 2 + (top - bottom) / 2 / base));
    return { base, target: target.addScaledVector(back, -target.y / back.y) };
  }

  /** dispose: false after a context loss, when the old GPU objects are already gone. */
  private clear(dispose = true) {
    for (const t of [...this.lifted.keys()]) this.drop(t, dispose);
    if (dispose) for (const o of this.town.children) (o as THREE.InstancedMesh).dispose();
    this.town.clear();
    this.pickable = [];
    this.pieces.clear();
    this.shapes.clear();
  }

  /** Rebuild every instanced part from the current map. */
  private build(dispose = true) {
    const map = this.map!;
    this.clear(dispose);
    const W = map.width;
    const H = map.height;
    const all: Piece[] = [];
    const put = (part: Part, tile: number, c: number, sx: number, sy: number, sz: number, x: number, y: number, z: number, rotY = 0) =>
      all.push({ part, tile, c, m: new THREE.Matrix4().compose(_v.set(x, y, z), _q.setFromAxisAngle(Y, rotY), _s.set(sx, sy, sz)) });
    const tree = (tile: number, x: number, z: number, s: number, seed: number) => {
      put('trunk', tile, P.trunk, 0.05 * s, 0.14 * s, 0.05 * s, x, 0.07 * s, z);
      put('crown', tile, P.tree, 0.36 * s, 0.4 * s, 0.36 * s, x, 0.26 * s, z, rnd(seed, 9) * 6);
    };

    for (let y = 0; y < H; y++)
      for (let x = 0; x < W; x++) {
        const t = y * W + x;
        const cx = x + 0.5 - W / 2;
        const cz = y + 0.5 - H / 2;
        const road = (dx: number, dy: number) => isRoadAt(map, x + dx, y + dy);
        if (map.tiles[t] === 1) {
          put('road', -1, P.road, 1, 0.03, 1, cx, 0.015, cz);
          if (road(-1, 0) && road(1, 0) && !road(0, -1) && !road(0, 1)) put('dash', -1, P.dash, 0.38, 0.004, 0.045, cx, 0.033, cz);
          if (road(0, -1) && road(0, 1) && !road(-1, 0) && !road(1, 0)) put('dash', -1, P.dash, 0.045, 0.004, 0.38, cx, 0.033, cz);
          continue;
        }
        const s = shapeOf(map, t);
        if (!s) {
          if (DIRS.some(([dx, dy]) => road(dx, dy)) && rnd(t, 3) < 0.22) tree(-1, cx + (rnd(t, 4) - 0.5) * 0.4, cz + (rnd(t, 5) - 0.5) * 0.4, 0.9 + rnd(t, 6) * 0.4, t);
          continue;
        }
        this.shapes.set(t, s);
        const b = (part: Part, c: number, sx: number, sy: number, sz: number, ox: number, oy: number, oz: number) => put(part, t, c, sx, sy, sz, cx + ox, oy, cz + oz);
        if (s.kind === 'park') {
          b('pad', P.park, 0.96, 0.04, 0.96, 0, 0.02, 0);
          s.trees.forEach(([tx, tz, sc], n) => tree(t, cx + tx, cz + tz, sc, t + n));
          continue;
        }
        const { w, h, kind } = s;
        const wall: Part = `wall-${kind}`;
        const wc = P.wall[kind];
        const rc = P.roof[kind];
        b('lot', P.lot, 0.98, 0.024, 0.98, 0, 0.012, 0);
        if (kind === 'home') {
          b(wall, wc, w, h, w, 0, h / 2, 0);
          b('hip', rc, w * 1.08, s.roof, w * 1.08, 0, h + s.roof / 2, 0);
        } else if (kind === 'work') {
          b(wall, wc, w, h, w, 0, h / 2, 0);
          for (let f = 0; f < s.floors; f++) b('band', P.band, w + 0.012, FLOOR_H * 0.12, w + 0.012, 0, f * FLOOR_H + FLOOR_H * 0.55, 0);
          b('slab', rc, w + 0.03, 0.04, w + 0.03, 0, h + 0.02, 0);
          b('slab', rc, 0.2, 0.1, 0.16, 0.1, h + 0.09, -0.08);
        } else if (kind === 'shop') {
          const [fx, fz] = s.face;
          b(wall, wc, w, h, w, 0, h / 2, 0);
          b('slab', rc, w + 0.04, 0.04, w + 0.04, 0, h + 0.02, 0);
          b('awning', P.awning, fx ? 0.16 : w * 0.9, 0.025, fz ? 0.16 : w * 0.9, fx * (w / 2 + 0.08), h * 0.62, fz * (w / 2 + 0.08));
        } else {
          b('slab', rc, 0.92, 0.1, 0.92, 0, 0.05, 0);
          b(wall, wc, w, 0.48, w, 0, 0.34, 0);
          b('dome', P.dome, 0.46, 0.46, 0.46, 0, s.h, 0);
        }
      }

    const byPart = new Map<Part, Piece[]>();
    for (const p of all) {
      byPart.set(p.part, [...(byPart.get(p.part) ?? []), p]);
      if (p.tile >= 0) this.pieces.set(p.tile, [...(this.pieces.get(p.tile) ?? []), p]);
    }
    for (const [part, list] of byPart) {
      const mesh = new THREE.InstancedMesh(this.geos[PARTS[part].geo], this.mats[part], list.length);
      list.forEach((p, i) => {
        mesh.setMatrixAt(i, p.m);
        mesh.setColorAt(i, _c.setHex(p.c));
        p.mesh = mesh;
        p.i = i;
      });
      mesh.castShadow = PARTS[part].cast;
      mesh.receiveShadow = true;
      mesh.userData.tiles = list.map((p) => p.tile);
      this.town.add(mesh);
      if (PARTS[part].pick) this.pickable.push(mesh);
    }

    this.ground.scale.set(W + 3, 0.1, H + 3);
    const half = Math.hypot(W, H) / 2 + 2;
    Object.assign(this.sun.shadow.camera, { left: -half, right: half, top: half, bottom: -half });
    this.sun.shadow.camera.updateProjectionMatrix();
    if (this.raised !== null && this.pieces.has(this.raised)) this.lift(this.raised, LIFT);
    this.invalidate();
  }

  /** Swap a building's instances for one group that can rise. */
  private lift(tile: number, y: number) {
    const pieces = this.pieces.get(tile);
    if (!pieces) return;
    const g = new THREE.Group();
    g.position.y = y;
    for (const p of pieces) {
      const m = new THREE.Mesh(this.geos[PARTS[p.part].geo], this.mats[p.part].clone());
      (m.material as THREE.MeshStandardMaterial).color.setHex(p.c);
      m.matrixAutoUpdate = false;
      m.matrix.copy(p.m);
      m.castShadow = PARTS[p.part].cast;
      m.receiveShadow = true;
      m.userData.tile = tile;
      g.add(m);
      this.place(p, HIDDEN);
    }
    this.lifted.set(tile, g);
    this.scene.add(g);
  }

  /** Put a lifted building back into the instances. */
  private drop(tile: number, dispose = true) {
    const g = this.lifted.get(tile)!;
    if (dispose) g.children.forEach((m) => ((m as THREE.Mesh).material as THREE.Material).dispose());
    this.scene.remove(g);
    this.lifted.delete(tile);
    for (const p of this.pieces.get(tile) ?? []) this.place(p, p.m);
    this.dirty = true;
  }

  private place(p: Piece, m: THREE.Matrix4) {
    p.mesh!.setMatrixAt(p.i!, m);
    p.mesh!.instanceMatrix.needsUpdate = true;
  }
}
