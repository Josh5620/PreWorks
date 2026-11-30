// Residents and cars as four InstancedMeshes (figures, white bases, heading arrows, cars) plus the selected ring,
// so the draw calls stay the same however many move. Positions are grid coordinates (see lib/movers.ts).
import * as THREE from 'three';
import { token } from '../colour';
import type { Mover } from '../movers';
import { WASH_ORDER } from './overlays';

const START = 64;
const _m = new THREE.Matrix4();
const _p = new THREE.Vector3();
const _q = new THREE.Quaternion();
const _s = new THREE.Vector3();
const UP = new THREE.Vector3(0, 1, 0);

/** Transparent with a renderOrder above the night wash, so nobody is dimmed (the 2D map drew them after the wash). */
const mat = (color: string, lit = true) => {
  const p = { color, transparent: true, side: THREE.DoubleSide };
  return lit ? new THREE.MeshStandardMaterial({ ...p, roughness: 0.92, metalness: 0 }) : new THREE.MeshBasicMaterial(p);
};

class Batch {
  mesh: THREE.InstancedMesh;
  n = 0;
  constructor(private parent: THREE.Group, private geo: THREE.BufferGeometry, private material: THREE.Material, private order: number, shadow: boolean, cap = START) {
    this.mesh = this.make(cap, shadow);
  }
  private make(cap: number, shadow = this.mesh?.castShadow ?? false) {
    const m = new THREE.InstancedMesh(this.geo, this.material, cap);
    m.frustumCulled = false;
    m.castShadow = shadow;
    m.renderOrder = this.order;
    m.count = 0;
    this.parent.add(m);
    return m;
  }
  begin(need: number) {
    if (need > this.mesh.instanceMatrix.count) {
      let cap = this.mesh.instanceMatrix.count;
      while (cap < need) cap *= 2; // doubling: a buffer cannot grow in place
      this.parent.remove(this.mesh);
      this.mesh.dispose();
      this.mesh = this.make(cap);
    }
    this.n = 0;
  }
  add(x: number, y: number, z: number, rot: number, sx = 1, sy = 1, sz = 1) {
    this.mesh.setMatrixAt(this.n++, _m.compose(_p.set(x, y, z), _q.setFromAxisAngle(UP, rot), _s.set(sx, sy, sz)));
  }
  end() {
    this.mesh.count = this.n;
    this.mesh.instanceMatrix.needsUpdate = true;
  }
  dispose() {
    this.parent.remove(this.mesh);
    this.mesh.dispose();
  }
}

export class Movers3d {
  readonly group = new THREE.Group();
  private geos: THREE.BufferGeometry[] = [];
  private mats: THREE.Material[] = [];
  private figures!: Batch;
  private bases!: Batch;
  private arrows!: Batch;
  private cars!: Batch;
  private ring!: THREE.Mesh;
  private halo!: THREE.Mesh;

  /** Everything is made on first use, when the CSS tokens are certainly loaded. */
  private init() {
    const g = this.group;
    const geo = <T extends THREE.BufferGeometry>(x: T) => (this.geos.push(x), x);
    const m = <T extends THREE.Material>(x: T) => (this.mats.push(x), x);
    const ink = m(mat(token('--map-ink')));
    // residents stand well above the traffic: a tall ink figure on a wide white disc, with a bold heading arrow
    const arrow = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute([0.46, 0, 0, 0.25, 0, -0.11, 0.25, 0, 0.11], 3));
    arrow.computeVertexNormals();
    const flat = (r0: number, r1: number) => geo(new THREE.RingGeometry(r0, r1, 40).rotateX(-Math.PI / 2));
    this.figures = new Batch(g, geo(new THREE.CapsuleGeometry(0.095, 0.19, 6, 12)), ink, WASH_ORDER + 3, true);
    this.bases = new Batch(g, geo(new THREE.CylinderGeometry(0.2, 0.2, 0.03, 24)), m(mat('#ffffff')), WASH_ORDER + 2, false);
    this.arrows = new Batch(g, geo(arrow), m(mat(token('--map-ink'), false)), WASH_ORDER + 2, false);
    this.cars = new Batch(g, geo(new THREE.BoxGeometry(1, 1, 1)), m(mat(token('--car'))), WASH_ORDER + 1, true);
    this.halo = new THREE.Mesh(flat(0.38, 0.44), m(mat('#ffffff', false)));
    this.ring = new THREE.Mesh(flat(0.3, 0.38), m(mat(token('--map-action'), false)));
    this.halo.renderOrder = WASH_ORDER + 4;
    this.ring.renderOrder = WASH_ORDER + 5;
    this.halo.visible = this.ring.visible = false;
    g.add(this.halo, this.ring);
  }

  /** Grid coordinates to the scene: the town is centred on the origin, a tile's centre is x + 0.5. */
  set(list: Mover[], selected: number | null, W: number, H: number) {
    if (!this.figures) this.init();
    this.group.position.set(-W / 2, 0, -H / 2);
    const people = list.filter((o) => !o.car);
    const cars = list.filter((o) => o.car);
    this.figures.begin(people.length);
    this.bases.begin(people.length);
    this.arrows.begin(people.length);
    this.cars.begin(cars.length);
    let sel: Mover | undefined;
    for (const o of people) {
      const heading = Math.atan2(-o.uy, o.ux); // world z is grid y
      this.figures.add(o.gx, 0.25, o.gy, 0);
      this.bases.add(o.gx, 0.05, o.gy, 0);
      if (o.ux || o.uy) this.arrows.add(o.gx, 0.07, o.gy, heading);
      if (o.id === selected) sel = o;
    }
    for (const o of cars) this.cars.add(o.gx, 0.08, o.gy, Math.atan2(-o.uy, o.ux), 0.26, 0.1, 0.14);
    for (const b of [this.figures, this.bases, this.arrows, this.cars]) b.end();
    this.halo.visible = this.ring.visible = !!sel;
    if (sel) {
      this.halo.position.set(sel.gx, 0.05, sel.gy);
      this.ring.position.set(sel.gx, 0.052, sel.gy);
    }
  }

  dispose() {
    if (!this.figures) return;
    for (const b of [this.figures, this.bases, this.arrows, this.cars]) b.dispose();
    this.geos.forEach((x) => x.dispose());
    this.mats.forEach((x) => x.dispose());
    this.group.clear();
    this.geos = [];
    this.mats = [];
    this.figures = undefined as never;
  }
}
