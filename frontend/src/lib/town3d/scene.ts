// The 3D town: buildings drawn as instanced parts, an orbit camera fitted to the map, and tile picking.
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { CityMap } from '../../api';
import { xyOf } from '../geometry';
import type { Insets } from './index';
import { buildingParts, DIRS, emptyTileTrees, GLASS, isRoadAt, PARTS, shapeOf, topOfShape, type Geo, type Part, type Shape } from './buildings';
import type { Mover } from '../movers';
import { Movers3d } from './movers3d';
import { buildOverlays, disposeOverlays, homeTints, type Overlays } from './overlays';
import { PALETTE as P } from './palette';

export type DragMode = 'look' | 'tool';

/** The one wording every map shows when it cannot draw the town. */
export const NO_WEBGL_TEXT = "This computer can't show the 3D map. Try another browser or update the graphics driver.";

export class NoWebGL extends Error {
  constructor() {
    super('This computer could not start 3D drawing (WebGL).');
    this.name = 'NoWebGL';
  }
}

const AZIMUTH = Math.PI / 4;
const POLAR = 0.96;
const LIFT = 0.28;
/** Road width inside its kerbs. */
const LANE = 0.76;
const CAM_DIST = 100;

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
const _e = new THREE.Euler(0, 0, 0, 'YXZ');
const _v = new THREE.Vector3();
const _s = new THREE.Vector3();
const _c = new THREE.Color();
const Y = new THREE.Vector3(0, 1, 0);

export class TownScene {
  readonly canvas: HTMLCanvasElement;
  /** Dev builds only: for forcing a context loss from the console. */
  __debugRenderer?: THREE.WebGLRenderer;
  /** Live maps: told true when the drawing context has been gone for 3 s (the canvas is hidden), false when it is back. */
  onGone?: (gone: boolean) => void;

  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 500);
  private controls: OrbitControls;
  private sun = new THREE.DirectionalLight(0xfff0dc, 3.3); // a warm, crisp sun with deep shadows
  private geos: Record<Geo, THREE.BufferGeometry>;
  private mats: Record<Part, THREE.MeshStandardMaterial>;
  private ground: THREE.Mesh;
  private town = new THREE.Group();
  private over = new THREE.Group();
  private overlays: Overlays = {};
  private movers = new Movers3d();
  private lastMovers: [Mover[], number | null] = [[], null];
  /** Upset homes: tile to [wall, roof] colour. */
  private tints = new Map<number, [number, number]>();
  private raycaster = new THREE.Raycaster();
  private observer: ResizeObserver;
  private insets: Insets;
  private shared: boolean;

  private map: CityMap | null = null;
  private shapes = new Map<number, Shape>();
  private pieces = new Map<number, Piece[]>();
  private pickable: THREE.Object3D[] = [];
  private raised: number | null = null;
  private lifted = new Map<number, THREE.Group>();
  private frames = new Set<() => void>();
  private base = 1; // px per world unit at zoom 1
  private moved = false;
  private dragging = false;
  private dirty = true;
  private last = 0;
  private lostTimer = 0;

  constructor(
    private host: HTMLElement,
    opts: { insets?: Insets; renderer?: THREE.WebGLRenderer; background?: number } = {},
  ) {
    // a borrowed renderer (see still.ts) makes this a one-shot picture: no loop, no listeners, nothing in the page
    this.shared = !!opts.renderer;
    try {
      this.renderer = opts.renderer ?? new THREE.WebGLRenderer({ antialias: true });
    } catch {
      throw new NoWebGL();
    }
    this.insets = opts.insets ?? { top: 0, right: 0, bottom: 0, left: 0 };
    const r = this.renderer;
    if (!this.shared) r.setPixelRatio(Math.min(devicePixelRatio, 2));
    r.shadowMap.enabled = true;
    r.shadowMap.type = THREE.PCFShadowMap; // three 0.187 dropped PCFSoftShadowMap and falls back to this (soft-filtered) one
    this.canvas = r.domElement;
    if (!this.shared) {
      this.canvas.style.display = 'block';
      host.prepend(this.canvas);
    }
    if (import.meta.env.DEV) this.__debugRenderer = r;
    // test hook: the browser tests click a tile at a point that picks back to it (live maps only: a still's canvas is shared)
    if (!this.shared) (this.canvas as HTMLCanvasElement & { townPoint?: (tile: number) => [number, number] | null }).townPoint = (t) => this.townPoint(t);

    this.geos = {
      box: new THREE.BoxGeometry(1, 1, 1),
      roof: new THREE.CylinderGeometry(0, 0.5, 1, 4, 1).rotateY(Math.PI / 4).scale(Math.SQRT2, 1, Math.SQRT2),
      dome: new THREE.SphereGeometry(0.5, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2),
      crown: new THREE.IcosahedronGeometry(0.5, 1),
      trunk: new THREE.CylinderGeometry(0.5, 0.5, 1, 6),
      cyl: new THREE.CylinderGeometry(0.5, 0.5, 1, 14),
    };
    this.mats = Object.fromEntries(
      (Object.keys(PARTS) as Part[]).map((p) => [
        p,
        new THREE.MeshStandardMaterial(GLASS.has(p) ? { roughness: 0.25, metalness: 0.15 } : { roughness: 0.92, metalness: 0, flatShading: p === 'crown' }),
      ]),
    ) as Record<Part, THREE.MeshStandardMaterial>;

    const s = this.scene;
    s.background = new THREE.Color(opts.background ?? P.bg);
    s.add(new THREE.HemisphereLight(0xeef4ff, 0xcfd8c8, 1.0));
    this.sun.position.set(-8, 18, 7).setLength(60);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.normalBias = 0.02;
    Object.assign(this.sun.shadow.camera, { near: 1, far: 140 });
    this.ground = new THREE.Mesh(this.geos.box, new THREE.MeshStandardMaterial({ color: P.ground, roughness: 0.92, metalness: 0 }));
    this.ground.position.y = -0.05;
    this.ground.receiveShadow = true;
    s.add(this.sun, this.ground, this.town, this.over, this.movers.group);

    this.controls = new OrbitControls(this.camera, this.canvas);
    Object.assign(this.controls, { enableDamping: true, screenSpacePanning: true, minZoom: 0.6, maxZoom: 5, minPolarAngle: 0.15, maxPolarAngle: 1.3 });
    this.controls.addEventListener('change', this.onChange);
    this.controls.addEventListener('start', () => (this.dragging = true));
    this.controls.addEventListener('end', () => (this.dragging = false));
    this.setDragMode('look');

    this.observer = new ResizeObserver(() => this.resize());
    if (this.shared) return;
    this.canvas.addEventListener('webglcontextlost', this.onLost);
    this.canvas.addEventListener('webglcontextrestored', this.onRestored);
    this.observer.observe(host);
    this.resize();
    r.setAnimationLoop(this.tick);
  }

  /** Shared-renderer mode: draw the town once at the default view and return the pixels (host is a stub with a size). */
  stillImage(dpr: number): HTMLCanvasElement {
    const w = this.host.clientWidth;
    const h = this.host.clientHeight;
    this.renderer.setPixelRatio(dpr);
    this.renderer.setSize(w, h, false);
    this.resetView();
    this.renderer.render(this.scene, this.camera);
    const out = document.createElement('canvas');
    out.width = this.canvas.width;
    out.height = this.canvas.height;
    out.getContext('2d')!.drawImage(this.canvas, 0, 0);
    return out;
  }

  /** Ask for a redraw on the next frame. */
  invalidate = () => {
    this.dirty = true;
  };

  /** keepView: the same town with edits, so the camera stays put even if never moved (the builder's next stroke lands
   *  where the person aims). Otherwise a new town, or an untouched view, is fitted again. */
  setMap(map: CityMap, opts: { keepView?: boolean } = {}): void {
    const prev = this.map;
    this.map = map;
    this.build();
    this.setMovers(...this.lastMovers); // the town's centre moved
    if (!prev || prev.width !== map.width || prev.height !== map.height || (!this.moved && !opts.keepView)) this.resetView();
  }

  setDragMode(m: DragMode): void {
    this.controls.mouseButtons =
      m === 'look'
        ? { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }
        : { LEFT: null, MIDDLE: THREE.MOUSE.ROTATE, RIGHT: THREE.MOUSE.PAN };
  }

  /** New room round the town (a tool row grew, say). Refits only while the person has not moved the camera. */
  setInsets(i: Insets): void {
    this.insets = i;
    if (this.map && !this.moved) this.resetView();
  }

  setRaised(tile: number | null): void {
    if (tile === this.raised) return;
    this.raised = tile;
    if (tile !== null && !this.lifted.has(tile)) this.lift(tile, 0);
    this.invalidate();
  }

  /** Residents and cars (from moversAt) and the selected resident's id; call on every playback step. */
  setMovers(m: Mover[], selected: number | null): void {
    this.lastMovers = [m, selected];
    if (this.map) this.movers.set(m, selected, this.map.width, this.map.height);
    this.invalidate();
  }

  /** Replace every data layer drawn on the town (heat, upset, signs, route, editor marks...). */
  setOverlays(o: Overlays): void {
    this.overlays = o;
    if (this.map) this.drawOverlays();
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

  /** The town's middle across the screen, in host px (it may lie outside the host after a pan). */
  centreX(): number {
    this.camera.updateMatrixWorld();
    return ((_v.set(0, 0, 0).project(this.camera).x + 1) / 2) * this.host.clientWidth;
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
      const mid = lift + s.h / 2;
      const hw = s.w / 2;
      // body points first, then the wall top: the bare roof apex is too thin to survive a whole-pixel click
      pts.push([cx, cy, mid], [cx + hw, cy, mid], [cx - hw, cy, mid], [cx, cy + hw, mid], [cx, cy - hw, mid], [cx, cy, lift + s.h]);
    }
    pts.push([cx, cy, 0]);
    const r = this.canvas.getBoundingClientRect();
    for (const [gx, gy, hh] of pts) {
      const p = this.screenOf(gx, gy, hh);
      if (!p) continue;
      // a click event reports whole pixels, so test (and return) the pixel the browser will report
      const fx = Math.floor(r.left + p[0]);
      const fy = Math.floor(r.top + p[1]);
      if (this.pickTile(fx, fy) === tile) return [fx - r.left, fy - r.top];
    }
    return null;
  }

  onFrame(cb: () => void): () => void {
    this.frames.add(cb);
    return () => this.frames.delete(cb);
  }

  dispose(): void {
    if (!this.shared) this.renderer.setAnimationLoop(null);
    this.observer.disconnect();
    this.controls.dispose();
    if (!this.shared) {
      window.clearTimeout(this.lostTimer);
      this.canvas.removeEventListener('webglcontextlost', this.onLost);
      this.canvas.removeEventListener('webglcontextrestored', this.onRestored);
    }
    this.clear();
    disposeOverlays(this.over, this.geos);
    this.movers.dispose();
    Object.values(this.geos).forEach((g) => g.dispose());
    Object.values(this.mats).forEach((m) => m.dispose());
    (this.ground.material as THREE.Material).dispose();
    this.sun.shadow.dispose();
    this.frames.clear();
    if (this.shared) return; // the shared renderer outlives this picture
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
    if (this.map) this.canvas.dataset.ready = '1';
    this.frames.forEach((cb) => cb());
  };

  // Only a press that really turns, pans or zooms the camera counts as moving it; a plain click (OrbitControls
  // fires 'start' on any press) keeps the view refitting on resize.
  private onChange = () => {
    if (this.dragging) this.moved = true;
    this.invalidate();
  };

  // preventDefault asks the browser to give the context back; if it never does, the map says so instead of going blank
  private onLost = (e: Event) => {
    e.preventDefault();
    window.clearTimeout(this.lostTimer);
    this.lostTimer = window.setTimeout(() => {
      this.canvas.style.display = 'none';
      this.onGone?.(true);
    }, 3000);
  };

  private onRestored = () => {
    window.clearTimeout(this.lostTimer);
    this.canvas.style.display = 'block';
    this.onGone?.(false);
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

  /** Scale (px per unit) and orbit target that fit the built town (its roads and buildings plus a tile round them)
   *  inside the insets at the default angle; the empty plate may run past the frame. */
  private fit(): { base: number; target: THREE.Vector3 } {
    const map = this.map!;
    const W = map.width;
    const back = new THREE.Vector3().setFromSphericalCoords(1, POLAR, AZIMUTH);
    const right = Y.clone().cross(back).normalize();
    const up = back.clone().cross(right);
    const high = Math.max(0.5, ...[...this.shapes.values()].map(topOfShape));
    let [x0, x1, z0, z1] = [W, 0, map.height, 0];
    map.tiles.forEach((t, i) => {
      if (!t) return;
      [x0, x1] = [Math.min(x0, i % W), Math.max(x1, (i % W) + 1)];
      [z0, z1] = [Math.min(z0, Math.floor(i / W)), Math.max(z1, Math.floor(i / W) + 1)];
    });
    if (x0 >= x1) [x0, x1, z0, z1] = [0, W, 0, map.height]; // nothing built: the whole plate
    let [u0, u1, v0, v1] = [Infinity, -Infinity, Infinity, -Infinity];
    for (const x of [x0 - 1 - W / 2, x1 + 1 - W / 2])
      for (const z of [z0 - 1 - map.height / 2, z1 + 1 - map.height / 2])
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
    const put = (part: Part, tile: number, c: number, sx: number, sy: number, sz: number, x: number, y: number, z: number, rotY = 0, rotX = 0) =>
      all.push({ part, tile, c, m: new THREE.Matrix4().compose(_v.set(x, y, z), _q.setFromEuler(_e.set(rotX, rotY, 0)), _s.set(sx, sy, sz)) });

    for (let y = 0; y < H; y++)
      for (let x = 0; x < W; x++) {
        const t = y * W + x;
        const cx = x + 0.5 - W / 2;
        const cz = y + 0.5 - H / 2;
        const road = (dx: number, dy: number) => isRoadAt(map, x + dx, y + dy);
        if (map.tiles[t] === 1) {
          // asphalt inside pale kerbs, joined to each road next to it
          put('kerb', -1, P.kerb, 1, 0.03, 1, cx, 0.015, cz);
          put('road', -1, P.road, LANE, 0.034, LANE, cx, 0.017, cz);
          const gap = (1 - LANE) / 2 + 0.002;
          const off = LANE / 2 + (1 - LANE) / 4;
          for (const [dx, dy] of DIRS) if (road(dx, dy)) put('road', -1, P.road, dx ? gap : LANE, 0.034, dy ? gap : LANE, cx + dx * off, 0.017, cz + dy * off);
          if (road(-1, 0) && road(1, 0) && !road(0, -1) && !road(0, 1)) put('dash', -1, P.dash, 0.4, 0.004, 0.04, cx, 0.036, cz);
          if (road(0, -1) && road(0, 1) && !road(-1, 0) && !road(1, 0)) put('dash', -1, P.dash, 0.04, 0.004, 0.4, cx, 0.036, cz);
          continue;
        }
        const s = shapeOf(map, t);
        if (!s) {
          emptyTileTrees(map, t, (pt, c, sx, sy, sz, ox, oy, oz, r) => put(pt, -1, c, sx, sy, sz, cx + ox, oy, cz + oz, r));
          continue;
        }
        this.shapes.set(t, s);
        buildingParts(s, t, (pt, c, sx, sy, sz, ox, oy, oz, r, tilt) => put(pt, t, c, sx, sy, sz, cx + ox, oy, cz + oz, r, tilt));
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
    this.tints.clear(); // the new instances (and the lifted copy below) carry the plain colours
    if (this.raised !== null && this.pieces.has(this.raised)) this.lift(this.raised, LIFT);
    this.drawOverlays(dispose);
  }

  /** Rebuild the overlay group for the current map and retint upset homes (instances and any lifted group). */
  private drawOverlays(dispose = true) {
    const map = this.map!;
    if (dispose) disposeOverlays(this.over, this.geos);
    this.over.clear();
    this.over.add(buildOverlays(this.overlays, map, this.geos));
    const want = homeTints(map, this.overlays.homeUpset, this.shapes);
    for (const t of new Set([...this.tints.keys(), ...want.keys()])) {
      const [wall, roof] = want.get(t) ?? [null, null];
      if (this.tints.get(t)?.[0] === wall && this.tints.get(t)?.[1] === roof) continue;
      const g = this.lifted.get(t);
      this.pieces.get(t)?.forEach((p, i) => {
        const c = p.part === 'wall-home' ? (wall ?? p.c) : p.part === 'hip' ? (roof ?? p.c) : p.c;
        p.mesh!.setColorAt(p.i!, _c.setHex(c));
        p.mesh!.instanceColor!.needsUpdate = true;
        if (g) ((g.children[i] as THREE.Mesh).material as THREE.MeshStandardMaterial).color.setHex(c);
      });
    }
    this.tints = want;
    this.invalidate();
  }

  /** A piece's colour now: upset homes are tinted. */
  private colourOf(p: Piece): number {
    const t = this.tints.get(p.tile);
    return t && p.part === 'wall-home' ? t[0] : t && p.part === 'hip' ? t[1] : p.c;
  }

  /** Swap a building's instances for one group that can rise. */
  private lift(tile: number, y: number) {
    const pieces = this.pieces.get(tile);
    if (!pieces) return;
    const g = new THREE.Group();
    g.position.y = y;
    for (const p of pieces) {
      const m = new THREE.Mesh(this.geos[PARTS[p.part].geo], this.mats[p.part].clone());
      (m.material as THREE.MeshStandardMaterial).color.setHex(this.colourOf(p));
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
