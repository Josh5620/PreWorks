// Dev-only check page for the 3D town: npm run dev, then open /dev/town3d.html (?night for night). Not part of the build.
// It sets one of every overlay so each can be checked by eye.
import '../src/styles/tokens.css'; // the overlay colours are read from these
import { fetchMapFor, TILE_ROAD, type RunConfig } from '../src/api';
import { TownScene, type Overlays } from '../src/lib/town3d';

const scene = new TownScene(document.getElementById('host')!, { insets: { top: 40, right: 40, bottom: 40, left: 40 } });
(window as unknown as { scene: TownScene }).scene = scene;
const map = await fetchMapFor({ map: { layout: 'town2', seed: 1, edits: [] } } as unknown as RunConfig);
scene.setMap(map);

const W = map.width;
const all = map.tiles.map((_, t) => t);
const road = (t: number) => map.tiles[t] === TILE_ROAD;
const roads = all.filter(road);
const empty = all.filter((t) => map.tiles[t] === 0);
const of = (kind: string) => map.places.filter((p) => p.kind === kind);
const homes = of('home');
// a straight run of road along the middle road row, then down the first crossing road
const row = Math.floor(roads[Math.floor(roads.length / 2)] / W);
const run = roads.filter((t) => Math.floor(t / W) === row).slice(0, 8);
const down = [1, 2, 3, 4].map((k) => run[run.length - 1] + k * W).filter(road);

const overlays: Overlays = {
  homeUpset: new Map(homes.slice(0, 12).map((p, i) => [p.place_id, [0.1, 0.3, 0.5, 0.7, 0.9][i % 5]])),
  heat: new Map(roads.slice(40, 70).map((t, i) => [t, [1, 3, 7][i % 3]])),
  areas: roads.slice(90, 96),
  signs: [
    { tiles: [roads[120]], kind: 'roadblock', state: 'on' },
    { tiles: roads.slice(140, 143), kind: 'road_closure', state: 'soon' },
    { tiles: [of('work')[0].building], kind: 'construction', state: 'on' },
    { tiles: [of('shop')[0].building], kind: 'construction', state: 'ended' },
  ],
  streets: [{ tiles: roads.slice(160, 168), colour: '--u3' }],
  route: [...run, ...down],
  rings: [
    { tile: homes[4].building, style: 'worst' },
    { tile: homes[8].building, style: 'pin' },
  ],
  selectedBox: [of('civic')[0].building],
  squares: [
    { tile: empty[10], style: 'ok' },
    { tile: empty[20], style: 'bad' },
    { tile: empty[30], style: 'cursor' },
    { tile: roads[200], style: 'line-ok' },
    { tile: roads[201], style: 'line-ok' },
    { tile: roads[210], style: 'line-bad' },
  ],
  ghosts: [
    { tile: empty[10], kind: 'shop' },
    { tile: empty[40], kind: 'home' },
    { tile: empty[50], kind: 'work' },
    { tile: empty[60], kind: 'road' },
  ],
  night: new URLSearchParams(location.search).has('night'),
};
scene.setOverlays(overlays);
(window as unknown as { overlays: Overlays }).overlays = overlays;

// n movers on random road tiles (every 5th a car, id = index), the one at `sel` selected. ?movers=N draws them on load.
const dirs = [[1, 0], [0, 1], [-1, 0], [0, -1]];
const fake = (n: number, sel: number | null = 3) => {
  const list = Array.from({ length: n }, (_, i) => {
    const [x, y] = [roads[(i * 7919) % roads.length] % W, Math.floor(roads[(i * 7919) % roads.length] / W)];
    const [ux, uy] = dirs[i % 4];
    return { id: i, car: i % 5 === 4, gx: x + 0.5 + uy * 0.2, gy: y + 0.5 - ux * 0.2, ux, uy };
  });
  scene.setMovers(list, sel);
};
(window as unknown as { fake: typeof fake }).fake = fake;
const q = new URLSearchParams(location.search).get('movers');
if (q) fake(+q);
