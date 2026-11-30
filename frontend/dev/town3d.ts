// Dev-only check page for the 3D town: npm run dev, then open /dev/town3d.html. Not part of the build.
import { fetchMapFor, type RunConfig } from '../src/api';
import { TownScene } from '../src/lib/town3d';

const scene = new TownScene(document.getElementById('host')!, { insets: { top: 40, right: 40, bottom: 40, left: 40 } });
(window as unknown as { scene: TownScene }).scene = scene;
scene.setMap(await fetchMapFor({ map: { layout: 'town2', seed: 1, edits: [] } } as unknown as RunConfig));
