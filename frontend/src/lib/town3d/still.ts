// Still pictures of the 3D town for the small maps and the Report. Every still goes through ONE hidden WebGL renderer
// (browsers allow only a few live contexts), created on first use; each call builds the town on it through a
// short-lived TownScene, so the building and overlay code is the live scene's own.
import * as THREE from 'three';
import type { CityMap } from '../../api';
import type { Overlays } from './overlays';
import { NoWebGL, TownScene } from './scene';

let shared: THREE.WebGLRenderer | null = null;

/** The one renderer: made on first use, and replaced if the browser took its context away. */
function renderer(): THREE.WebGLRenderer {
  if (shared?.getContext().isContextLost()) {
    try {
      shared.dispose();
    } catch {
      // a dead context has nothing left to free
    }
    shared = null;
  }
  if (!shared) {
    try {
      shared = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    } catch {
      throw new NoWebGL();
    }
  }
  return shared;
}

/** The town at the default view as a fresh canvas of w*dpr by h*dpr px (draw it with drawImage), plus `project`:
 *  a tile's centre on the ground in CSS px of the w by h box. The picture is fitted inside `inset` px of margin;
 *  `background` replaces the dark ground round the town (the Report prints on light paper). */
export function renderStill(map: CityMap, overlays: Overlays, w: number, h: number, dpr: number, inset = 8, background?: number) {
  const host = { clientWidth: w, clientHeight: h } as HTMLElement;
  const scene = new TownScene(host, { insets: { top: inset, right: inset, bottom: inset, left: inset }, renderer: renderer(), background });
  try {
    scene.setMap(map);
    scene.setOverlays(overlays);
    const image = scene.stillImage(dpr);
    const project = (tile: number): [number, number] => scene.screenOf((tile % map.width) + 0.5, Math.floor(tile / map.width) + 0.5) ?? [w / 2, h / 2];
    return { image, project };
  } finally {
    scene.dispose();
  }
}
