import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { API } from './helpers';
import { splitsNetwork } from '../src/lib/geometry';
import type { CityMap } from '../src/api';

// The tester's sheet in the vault's uat-task-script, step by step, against the real API.
// Scenario A and B use the free scripted replies, so nothing here spends money.

interface MapView {
  width: number;
  height: number;
  tiles: number[];
  places: { place_id: number; kind: string; building: number }[];
}

const ROAD = 1;
const SCREENS = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'docs', 'screens');

/** The town new runs are made on. */
/** The map New Run shows: its street plan and the building mix its town line names. */
async function mapFor(request: APIRequestContext, page: Page, layout: string): Promise<MapView> {
  const line = (await page.locator('.townline').textContent()) ?? '';
  const mix = /buildings mix (\d+)/.exec(line)?.[1];
  if (!mix) throw new Error(`no building mix in "${line}"`);
  return (await request.get(`${API}/map?layout=${layout}&seed=${mix}`)).json();
}

/** The road tile nearest a point (x, y) on the map. */
function roadNear(map: MapView, x: number, y: number): number {
  let best = -1;
  let bestDistance = Infinity;
  map.tiles.forEach((t, i) => {
    const distance = Math.abs((i % map.width) - x) + Math.abs(Math.floor(i / map.width) - y);
    if (t === ROAD && distance < bestDistance) {
      best = i;
      bestDistance = distance;
    }
  });
  return best;
}

const centreRoad = (map: MapView) => roadNear(map, Math.floor(map.width / 2), Math.floor(map.height / 2));
const cornerRoad = (map: MapView) => roadNear(map, 0, 0);

/** Whether the map on the page shows this tile (the 3D town can hide one behind a tall building). */
const inView = (page: Page, tile: number) =>
  page.locator('canvas.mapcanvas').evaluate((c, t) => (c as HTMLCanvasElement & { townPoint?: (t: number) => unknown }).townPoint?.(t) !== null, tile);

/** The road tile nearest (x, y) that the map on the page shows. */
async function roadInViewNear(page: Page, map: MapView, x: number, y: number): Promise<number> {
  const roads = map.tiles.flatMap((t, i) => (t === ROAD ? [i] : []));
  const far = (i: number) => Math.abs((i % map.width) - x) + Math.abs(Math.floor(i / map.width) - y);
  for (const t of roads.sort((a, b) => far(a) - far(b))) if (await inView(page, t)) return t;
  throw new Error('no road in view');
}

/** Two ends of the first straight stretch of 4 road tiles (rows top to bottom, then x) that keeps clear of
 *  `avoid` and its neighbours, closed together with `avoid` leaves the roads in one piece, and has both ends in view. */
async function stretch(page: Page, map: MapView, avoid: number[]): Promise<[number, number]> {
  const near = new Set(avoid.flatMap((t) => [t, t - 1, t + 1, t - map.width, t + map.width]));
  for (let y = 0; y < map.height; y++)
    for (let x = 0; x + 3 < map.width; x++) {
      const run = [0, 1, 2, 3].map((k) => y * map.width + x + k);
      if (
        run.every((t) => map.tiles[t] === ROAD && !near.has(t)) &&
        !splitsNetwork(map as CityMap, new Set([...run, ...avoid])) &&
        (await inView(page, run[0])) &&
        (await inView(page, run[3]))
      )
        return [run[0], run[3]];
    }
  throw new Error('no straight road');
}

/** Click a tile on the visible map canvas, at a whole-pixel point the 3D town says picks back to it. */
async function clickTile(page: Page, tile: number) {
  const canvas = page.locator('canvas.mapcanvas');
  await expect(page.locator('canvas.mapcanvas[data-ready="1"]')).toBeVisible();
  // townPoint is relative to the scene's host, the canvas's parent; turned into page coordinates here
  const at = await canvas.evaluate((c, t) => {
    const p = (c as HTMLCanvasElement & { townPoint: (t: number) => [number, number] | null }).townPoint(t);
    const r = c.parentElement!.getBoundingClientRect();
    return p && [r.x + p[0], r.y + p[1]];
  }, tile);
  if (at === null) throw new Error(`tile ${tile} is not visible`);
  await page.mouse.click(at[0], at[1]);
}

/** The readout for a quarter-day, as "Day 3, midday" (matched at its start so day 1 never matches day 11). */
const tickText = (tick: number) => new RegExp(`^Day ${Math.floor(tick / 4) + 1}, ${['morning', 'midday', 'evening', 'night'][tick % 4]}`);

/** Move the viewer to a quarter-day (counting from 0) with the timeline's keys. */
async function goToQuarter(page: Page, tick: number) {
  const slider = page.getByRole('slider', { name: 'Timeline of the disruption index' });
  await slider.focus();
  await page.keyboard.press('Home');
  for (let k = 0; k < tick; k++) await page.keyboard.press('ArrowRight');
  await expect(page.locator('.readout')).toContainText(tickText(tick));
}

/** The first quarter-day at which a run's disruption index is highest. */
async function peakTick(request: APIRequestContext, name: string): Promise<number> {
  const runs: { run_id: string; name: string | null }[] = await (await request.get(`${API}/runs`)).json();
  const run = runs.find((r) => r.name === name);
  const index: { all: [number, number][] } = await (await request.get(`${API}/runs/${run?.run_id}/index`)).json();
  let best = index.all[0];
  for (const p of index.all) if (p[1] > best[1]) best = p;
  return best[0];
}

async function startScenario(request: APIRequestContext, name: string, tile: number) {
  const response = await request.post(`${API}/runs`, {
    data: {
      name,
      seed: 1,
      agents: 40,
      ticks: 40,
      decider: 'scripted',
      disruptions: [{ kind: 'roadblock', tiles: [tile], severity: 0.8, start_tick: 4, duration: 20 }],
    },
  });
  expect(response.status()).toBe(202);
}

async function noItalics(page: Page) {
  const slanted = await page.evaluate(() => [...document.querySelectorAll('body *')].filter((e) => getComputedStyle(e).fontStyle !== 'normal').length);
  expect(slanted).toBe(0);
}
async function fits1366(page: Page) {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.waitForTimeout(200);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1366);
  await page.setViewportSize({ width: 1440, height: 1000 });
}

async function shot(page: Page, name: string) {
  mkdirSync(SCREENS, { recursive: true });
  await noItalics(page);
  await page.mouse.move(0, 0);
  await page.waitForTimeout(300);
  await page.screenshot({ path: join(SCREENS, `${name}.png`) });
}

/** Set a stepper or text field: clear it, type, and leave it. */
async function setField(page: Page, label: string | RegExp, value: string, scope = page.locator('body')) {
  const field = scope.getByLabel(label, { exact: typeof label === 'string' });
  await field.fill(value);
  await field.blur();
}

test('a tester can finish every task on the sheet', async ({ page, request }) => {
  const errors: string[] = [];
  let seed = '';
  page.on('pageerror', (e) => errors.push(e.message));
  const preview = page.getByRole('region', { name: 'Run preview' });

  // the scenarios below go straight to the API, which defaults to the original town, mix 1
  const firstMap: MapView = await (await request.get(`${API}/map`)).json();
  await startScenario(request, 'Scenario A', centreRoad(firstMap));
  await startScenario(request, 'Scenario B', cornerRoad(firstMap));
  await expect
    .poll(
      async () => {
        const runs: { status: string; name: string | null }[] = await (await request.get(`${API}/runs`)).json();
        return runs.filter((r) => r.name?.startsWith('Scenario') && r.status === 'complete').length;
      },
      { timeout: 120_000 },
    )
    .toBeGreaterThanOrEqual(2);

  await test.step('1. Find a run, open it, then press New run', async () => {
    await page.goto('/#/runs');
    await expect(page.getByRole('heading', { name: 'Runs', exact: true })).toBeVisible();
    await page.locator('tr', { hasText: 'Scenario A' }).locator('.statuscell').click();
    await expect(preview).toContainText('Scenario A');
    await expect(preview.locator('.minitown canvas')).toHaveAttribute('data-tick', String(await peakTick(request, 'Scenario A')));
    await expect(preview.getByRole('link', { name: 'Open' })).toBeVisible();
    await fits1366(page);
    await shot(page, 'runs');
    await page.getByRole('link', { name: 'Scenario A', exact: true }).click();
    await expect(page.locator('button.runplate')).toContainText('Scenario A');
    await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'New run' }).click();
    await expect(page.getByRole('heading', { name: 'New run' })).toBeVisible();
  });

  await test.step('1b. Pick the original street plan from the list of five', async () => {
    const plan = page.getByLabel('Street plan');
    await expect(plan.locator('option')).toHaveCount(5);
    await plan.selectOption('town2');
    await expect(page.locator('.townline')).toContainText(/^Original town, buildings mix \d+: 41 × 31 tiles/);
  });
  const map = await mapFor(request, page, 'town2');

  await test.step('2. Set the residents seed and keep 40 residents', async () => {
    await expect(page.locator('ol.steps > li')).toHaveCount(4);
    await expect(page.getByText('Map size')).toHaveCount(0);
    await page.getByRole('button', { name: 'Randomize' }).click();
    seed = await page.getByLabel('Residents seed').inputValue();
    await expect(page.getByLabel('Residents', { exact: true })).toHaveValue('40');
    await page.waitForTimeout(800);
  });

  const item = (n: number) => page.locator('.dis').nth(n);
  /** Open a disruption's editor, unless it is open already. */
  const openItem = async (n: number) => {
    const head = item(n).locator('button.head');
    if ((await head.getAttribute('aria-expanded')) !== 'true') await head.click();
  };

  // the roadblock's two spots: near the centre, then near the corner, each in view on the 3D town
  let centre = -1;
  let corner = -1;
  await test.step('3. Place a roadblock near the centre and set its values', async () => {
    centre = await roadInViewNear(page, map, Math.floor(map.width / 2), Math.floor(map.height / 2));
    corner = await roadInViewNear(page, map, 0, 0);
    await page.getByRole('group', { name: 'Tool' }).getByRole('button', { name: 'Roadblock' }).click();
    await clickTile(page, centre);
    await expect(item(0)).toContainText('Roadblock');
    await expect(page.locator('ol.steps > li').first()).toHaveAttribute('data-done', 'true');
    await item(0).getByLabel('Strength', { exact: true }).fill('0.8');
    await setField(page, 'Starts on day', '3', item(0));
    await item(0).getByLabel('At', { exact: true }).selectOption({ label: 'Morning' });
    await setField(page, 'Lasts (days)', '10', item(0));
    await expect(item(0)).toContainText('Day 3, morning, for 10 days');
  });

  await test.step('4. Place, edit and remove construction, then close a stretch of road', async () => {
    const place = map.places.find((p) => p.kind === 'work');
    if (!place) throw new Error('no workplace');
    await page.getByRole('group', { name: 'Tool' }).getByRole('button', { name: 'Construction' }).click();
    await clickTile(page, place.building);
    await expect(item(1)).toContainText('Construction');
    await setField(page, 'Lasts (days)', '5', item(1));
    await expect(item(1)).toContainText('for 5 days');
    await item(1).getByRole('button', { name: 'Remove', exact: true }).click();
    await expect(page.locator('.dis')).toHaveCount(1);

    const [from, to] = await stretch(page, map, [centre, corner]);
    await page.getByRole('group', { name: 'Tool' }).getByRole('button', { name: 'Road closure' }).click();
    await expect(page.locator('.hintsign')).toContainText('click where it starts on a road');
    await clickTile(page, from);
    await expect(page.locator('.hintsign')).toContainText('now click where it ends');
    await clickTile(page, to);
    await expect(item(1)).toContainText(/Road closure| closed/);
    await expect(item(1)).toContainText('4 tiles');
    await fits1366(page);
    await shot(page, 'new-run');
  });

  await test.step('A roadblock can be moved', async () => {
    await openItem(0);
    await item(0).getByRole('button', { name: 'Move', exact: true }).click();
    await expect(page.locator('.hintsign')).toContainText('Moving roadblock 1');
    await clickTile(page, corner);
    await expect(page.locator('.hintsign')).not.toContainText('Moving');
  });

  await test.step('5. Choose no AI, press Run and wait for the run to open', async () => {
    // The AI is the default now, so choose the free distance rule.
    await page.getByRole('radio', { name: /Distance rule \(no AI\)/ }).click();
    await expect(page.getByRole('radio', { name: /Distance rule \(no AI\)/ })).toHaveAttribute('aria-checked', 'true');
    await setField(page, 'Length in days', '6');
    await openItem(0);
    await setField(page, 'Lasts (days)', '2', item(0));
    await openItem(1);
    await setField(page, 'Starts on day', '2', item(1));
    await setField(page, 'Lasts (days)', '2', item(1));
    await page.getByRole('button', { name: 'Run', exact: true }).click();
    await expect(page).toHaveURL(/#\/runs\/run-/, { timeout: 30_000 });
    await expect(page.getByRole('button', { name: /^(Play|Pause)$/ })).toBeVisible({ timeout: 60_000 });
    // The roadblock was moved to the corner before the run started.
    const runs: { config: { seed: number; disruptions: { kind: string; tiles: number[] }[] } }[] = await (
      await request.get(`${API}/runs`)
    ).json();
    const own = runs.find((r) => r.config.seed === Number(seed));
    expect(own?.config.disruptions.find((d) => d.kind === 'roadblock')?.tiles).toEqual([corner]);
  });

  await test.step('7. Play, pause, change the speed, step and use the timeline', async () => {
    await expect(page.locator('.statusrow')).toContainText('Complete', { timeout: 60_000 });
    const play = page.getByRole('button', { name: /^(Play|Pause)$/ });
    if ((await play.getAttribute('aria-label')) === 'Pause') await play.click();
    // speed and stepping sit in the time bar's menu
    await page.getByLabel('Playback options').click();
    await page.getByRole('group', { name: 'Speed' }).getByRole('button', { name: '4x' }).click();
    await expect(page.getByRole('group', { name: 'Speed' }).getByRole('button', { name: '4x' })).toHaveAttribute('aria-pressed', 'true');
    await goToQuarter(page, 0);
    await page.getByRole('button', { name: 'Play' }).click();
    await expect(page.locator('.readout')).not.toHaveText(/^Day 1, morning/, { timeout: 30_000 });
    await page.getByRole('button', { name: 'Pause' }).click();
    const before = await page.locator('.readout').innerText();
    await page.getByLabel('Playback options').click();
    await page.getByRole('button', { name: 'Forward a quarter-day' }).click();
    await expect(page.locator('.readout')).not.toHaveText(before);
    await page.keyboard.press('Escape'); // close the playback menu
    await goToQuarter(page, 4);
  });

  await test.step('8. Say how upset the town was, and when it was worst', async () => {
    await page.getByRole('button', { name: /Jump to the worst moment/ }).click();
    await expect(page.getByRole('region', { name: 'The town now' })).toContainText('Whole-town upset');
    await expect(page.getByTitle('How upset the whole town is right now, 0 to 10. Higher is worse.')).toBeVisible();
    await page.getByRole('tab', { name: 'Disruptions' }).click();
    await expect(page.getByRole('region', { name: 'Disruptions' }).getByRole('button')).toHaveCount(2);
    await fits1366(page);
    await shot(page, 'viewer');
  });

  await test.step('Open the report of the finished run: the facts, and a note in place of the written analysis', async () => {
    await page.locator('.band').getByLabel('More run actions').click();
    await page.locator('.band').getByRole('link', { name: 'Run report' }).click();
    await expect(page).toHaveURL(/#\/runs\/run-[^/]+\/report$/);
    const tiles = page.getByRole('region', { name: 'The run in four numbers' });
    await expect(tiles).toContainText('Disruption index');
    await expect(tiles).toContainText(/\d+\s*of 40/);
    await expect(page.getByRole('heading', { name: 'Most impacted streets' })).toBeVisible();
    // streets with nobody upset are not ranked, so a calm run says so instead of a table
    await expect(
      page.locator('table.streets tbody tr').first().or(page.getByText('Nobody living near a disruption got upset.')),
    ).toContainText(/[1-9]\d* of \d+ upset|Nobody living near/);
    await expect(page.locator('table.feas tbody tr')).toHaveCount(2);
    await expect(page.getByText('decided without AI')).toBeVisible();
    await expect(page.getByText('one AI call')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Print or save as PDF' })).toBeVisible();
    await fits1366(page);
    await shot(page, 'report');
    await page.getByRole('link', { name: 'Back to the viewer' }).click();
    await expect(page.locator('button.runplate')).toBeVisible();
  });

  const ownRun = (await page.locator('button.runplate b').innerText()).trim();

  await test.step('The report of a scripted scenario (same residents every time) draws the 3D street map', async () => {
    const runs: { run_id: string; name: string | null }[] = await (await request.get(`${API}/runs`)).json();
    const reports = await Promise.all(
      runs.filter((r) => r.name?.startsWith('Scenario')).map(async (r) => ({ id: r.run_id, rep: await (await request.get(`${API}/runs/${r.run_id}/report`)).json() })),
    );
    const upset = reports.find((r) => r.rep.streets.some((st: { upset: number }) => st.upset > 0));
    expect(upset, 'a scripted scenario with an upset street').toBeTruthy();
    await page.goto(`/#/runs/${upset!.id}/report`);
    await expect(page.locator('.rmap canvas')).toHaveAttribute('data-ready', '1');
  });

  await test.step('9 and 10. Open Scenario A, click a resident, see their reactions and memory', async () => {
    await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Runs' }).click();
    await page.getByRole('link', { name: 'Scenario A', exact: true }).click();
    await expect(page.locator('button.runplate')).toContainText('Scenario A');
    const peakA = await peakTick(request, 'Scenario A');
    await expect(page.locator('.readout')).toContainText(tickText(peakA));
    await page.getByRole('button', { name: 'Play' }).click();
    await expect(page.locator('.readout')).toContainText('Day 1, morning');
    await page.getByRole('button', { name: 'Pause' }).click();
    await goToQuarter(page, 8);
    const first = page.locator('.panel .entry').first();
    await expect(first).toBeVisible({ timeout: 15_000 });
    await expect(first).not.toContainText(/\bA\d+\b/);
    await first.click();
    await expect(page.locator('.panel h2')).toHaveText(/Resident \d+/);
    await expect(page.getByRole('heading', { name: /How upset they were/ })).toBeVisible();
    await expect(page.getByRole('heading', { name: /Reactions so far/ })).toBeVisible();
    await expect(page.getByRole('heading', { name: /What they remember/ })).toBeVisible();
    await expect(page.locator('.panel h3').first()).toHaveText(/How upset they were/);
    await expect(page.locator('.traits')).toBeVisible();
    await expect(page.locator('.traits')).not.toBeEmpty();
    await expect(page.locator('.uchart')).toHaveAttribute('role', 'group');
    const mark = page.locator('.uchart .mark:not([data-tick="8"])').first();
    await expect(mark).toBeVisible();
    await expect(mark).toHaveAttribute('aria-label', /^Day \d+, \w+: /);
    const markTick = Number(await mark.getAttribute('data-tick'));
    await mark.focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('.readout')).toContainText(tickText(markTick));
    await shot(page, 'viewer-resident');
  });

  await test.step('A resident can also be picked by clicking them on the map', async () => {
    await page.getByRole('button', { name: 'Back to what residents said' }).click();
    await expect(page.locator('.panel h2')).toHaveText('What residents said');
    await expect(page.locator('canvas.mapcanvas')).not.toHaveAttribute('data-callout');
    // At night everyone is at home, so a resident's tile is known from the API.
    await goToQuarter(page, 3);
    const runs: { run_id: string; name: string | null }[] = await (await request.get(`${API}/runs`)).json();
    const scenario = runs.find((r) => r.name === 'Scenario A');
    const agents: { place_id: number }[] = await (await request.get(`${API}/runs/${scenario?.run_id}/agents/3`)).json();
    const home = firstMap.places.find((p) => p.place_id === agents[0].place_id);
    if (!home) throw new Error('no home');
    await page.waitForTimeout(400);
    await clickTile(page, home.building);
    await expect(page.locator('.placecard')).toBeVisible();
    // A resized window still clicks the right home; a rotate-drag closes nothing open and opens nothing new.
    await page.keyboard.press('Escape');
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.waitForTimeout(400); // the town refits to the new size first
    await clickTile(page, home.building);
    await expect(page.locator('.placecard')).toBeVisible();
    const c = (await page.locator('canvas.mapcanvas').boundingBox())!;
    await page.mouse.move(c.x + c.width / 2, c.y + c.height / 2);
    await page.mouse.down();
    await page.mouse.move(c.x + c.width / 2 + 60, c.y + c.height / 2, { steps: 5 });
    await page.mouse.up();
    await page.waitForTimeout(2000); // the turn eases to a stop before the next click is aimed
    await expect(page.locator('.placecard')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('.placecard')).toHaveCount(0);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.waitForTimeout(400); // the town refits to the new size first
    await clickTile(page, home.building);
    // a home opens its card; pick the first person who lives there
    await page.locator('.placecard').getByRole('button').first().click();
    await expect(page.locator('.panel h2')).toHaveText(/Resident \d+/);
    const picked = (await page.locator('.panel h2').innerText()).replace('Resident ', '');
    await expect(page.locator('canvas.mapcanvas')).toHaveAttribute('data-callout', picked);
  });

  await test.step('11. Compare Scenario A and B', async () => {
    await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Compare' }).click();
    await page.getByRole('checkbox', { name: 'Compare Scenario A' }).check();
    await page.getByRole('checkbox', { name: 'Compare Scenario B' }).check();
    await expect(page.getByRole('region', { name: 'Verdict' })).toContainText('Overall');
    await expect(page.getByRole('region', { name: 'Verdict' })).toContainText(/by \d+\.\d points|about the same/);
    await expect(page.locator('.towns .minitown canvas')).toHaveCount(2);
    await fits1366(page);
    await expect(page.locator('table.data tbody tr')).toHaveCount(2);
    await shot(page, 'compare');
  });

  await test.step('12. Reuse the settings of the run from step 5', async () => {
    await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Runs' }).click();
    await page.locator('tr', { hasText: ownRun }).locator('.statuscell').click();
    await expect(preview).toContainText('used the distance rule, so residents said nothing');
    await page.getByRole('link', { name: `Reuse the settings of ${ownRun}` }).click();
    await expect(page.getByRole('heading', { name: 'New run' })).toBeVisible();
    await expect(page.getByLabel('Residents seed')).toHaveValue(seed);
    await expect(page.locator('.dis')).toHaveCount(2);
    await expect(item(1)).toContainText(/Road closure| closed/);
  });

  await test.step('6 and 13. See its progress while it runs, then stop it', async () => {
    await setField(page, 'Length in days', '120');
    await page.getByRole('button', { name: 'Run', exact: true }).click();
    await expect(page.locator('.statusrow')).toContainText(/Quarter-day \d+ of 480 done/, { timeout: 30_000 });
    await shot(page, 'viewer-live');
    // The run lives on the server: leaving the page does not touch it.
    await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Runs' }).click();
    const row = page.locator('tr', { hasText: 'Running' }).first();
    await expect(row).toBeVisible();
    await row.locator('.statuscell').click();
    await expect(preview).toContainText('Still running');
    await expect(preview.getByRole('link', { name: 'Watch' })).toBeVisible();
    await row.getByRole('link', { name: 'Watch' }).click();
    await page.getByRole('button', { name: 'Stop run' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Stop run' }).click();
    await expect(page.locator('.statusrow')).toContainText(/Stopped after \d+ of 480 quarter-days/, { timeout: 60_000 });
    await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Runs' }).click();
    await expect(page.locator('tr', { hasText: 'Stopped' }).first()).toBeVisible();
    await page.locator('tr', { hasText: 'Stopped' }).first().getByRole('link', { name: 'Open' }).click();
  });

  await test.step('14. Export a run and read the file', async () => {
    // Fetches what the link points to: the browser's own save step is left to the dry run.
    await page.locator('.band').getByLabel('More run actions').click();
    const link = page.locator('.band').getByRole('link', { name: 'Export data' });
    await expect(link).toHaveAttribute('download', '');
    const response = await page.request.get((await link.getAttribute('href')) ?? '');
    expect(response.status()).toBe(200);
    expect(response.headers()['content-disposition']).toMatch(/attachment; filename=".+\.zip"/);
    expect((await response.body()).subarray(0, 2).toString()).toBe('PK');
  });

  await test.step('A run can be named from the viewer and keeps the name', async () => {
    await page.locator('button.runplate').click();
    await page.getByRole('dialog', { name: 'Run details' }).getByRole('button', { name: 'Rename' }).click();
    await page.getByRole('textbox', { name: 'Run name' }).fill('Stopped example');
    await page.getByRole('button', { name: 'Save name' }).click();
    await expect(page.locator('button.runplate')).toContainText('Stopped example');
    await shot(page, 'viewer-stopped');
  });

  expect(errors).toEqual([]);
});

test('a builder can paint the town a stroke at a time, and undo it', async ({ page, request }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  let previews = 0;
  page.on('request', (r) => r.url().includes('/api/map/preview') && previews++);
  await page.goto('/#/new');
  await expect(page.locator('.townline')).toContainText('buildings mix');
  const map = await mapFor(request, page, await page.getByLabel('Street plan').inputValue());
  const canvas = page.locator('canvas.mapcanvas');
  await expect(canvas).toHaveAttribute('data-ready', '1');
  /** A tile's spot on the page, or null when the town hides it. */
  const pointOf = (tile: number) =>
    canvas.evaluate((c, t) => {
      const p = (c as HTMLCanvasElement & { townPoint: (t: number) => [number, number] | null }).townPoint(t);
      const r = c.parentElement!.getBoundingClientRect();
      return p && ([r.x + p[0], r.y + p[1]] as [number, number]);
    }, tile);
  const tool = (group: string, name: string) => page.getByRole('group', { name: group }).getByRole('button', { name, exact: true });
  const empty = (t: number) => map.tiles[t] !== ROAD && !map.places.some((p) => p.building === t);
  const besideRoad = (t: number) => [t - 1, t + 1, t - map.width, t + map.width].some((n) => map.tiles[n] === ROAD);

  await tool('Tool', 'Edit map').click();
  await tool('Build', 'Road').click();
  // three empty tiles in a row, only the first beside a road (a spur), all in view: one drag paints them as one stroke
  let row: number[] = [];
  let points: [number, number][] = [];
  for (let t = 0; t < map.tiles.length && !row.length; t++) {
    const run = [t, t + 1, t + 2];
    if ((t % map.width) + 2 >= map.width || !run.every(empty) || !besideRoad(t) || besideRoad(t + 1) || besideRoad(t + 2)) continue;
    const at = await Promise.all(run.map(pointOf));
    if (at.every(Boolean)) [row, points] = [run, at as [number, number][]];
  }
  if (!row.length) throw new Error('no empty row in view');
  const previewed = page.waitForResponse((r) => r.url().includes('/api/map/preview'));
  await page.mouse.move(...points[0]);
  await page.mouse.down();
  await page.mouse.move(...points[1], { steps: 5 });
  await page.mouse.move(...points[2], { steps: 5 });
  await page.mouse.up();
  const painted: MapView = await (await previewed).json();
  expect(row.map((t) => painted.tiles[t])).toEqual([ROAD, ROAD, ROAD]);
  await expect(page.locator('.toast')).toHaveText('3 tiles changed.');
  await expect(page.locator('.townline')).toContainText('3 hand edits');
  expect(previews).toBe(1);

  // a click that would cut the roads in two: the simulator says no, and nothing is kept or stacked for Undo
  await tool('Build', 'Empty').click();
  let cut: [number, number] | null = null;
  for (let t = 0; t < painted.tiles.length && !cut; t++)
    if (painted.tiles[t] === ROAD && splitsNetwork(painted as CityMap, new Set([t]))) cut = await pointOf(t);
  if (!cut) throw new Error('no road in view that splits the network');
  await page.mouse.click(...cut);
  await expect(page.locator('.hintsign')).toContainText('split');
  await expect(page.locator('.townline')).toContainText('3 hand edits');
  await page.getByRole('button', { name: 'Undo' }).click();
  await expect(page.locator('.townline')).not.toContainText('hand edit');

  // a stroke the browser cancels half way (a touch taken over, an alert) is thrown away, not applied
  await tool('Build', 'Road').click();
  const asked = previews;
  await page.mouse.move(...points[0]);
  await page.mouse.down();
  await page.mouse.move(...points[1], { steps: 5 });
  await canvas.evaluate((c) => c.dispatchEvent(new PointerEvent('pointercancel', { bubbles: true, pointerId: 1 })));
  await page.mouse.up();
  await page.waitForTimeout(400);
  expect(previews).toBe(asked);
  await expect(page.locator('.townline')).not.toContainText('hand edit');

  // with a sign held, a right-drag moves the town and places nothing; a click with a 2 px wobble still places
  await tool('Tool', 'Roadblock').click();
  /** A road a roadblock may go on (closing it leaves the roads in one piece) that is in view, and its spot. */
  const roadInView = async (): Promise<[number, [number, number]]> => {
    for (let t = 0; t < map.tiles.length; t++) {
      if (map.tiles[t] !== ROAD || splitsNetwork(map as CityMap, new Set([t]))) continue;
      const p = await pointOf(t);
      if (p) return [t, p];
    }
    throw new Error('no road in view');
  };
  const [road, from] = await roadInView();
  await page.mouse.move(...from);
  await page.mouse.down({ button: 'right' });
  await page.mouse.move(from[0] + 80, from[1], { steps: 8 });
  await page.mouse.up({ button: 'right' });
  await page.waitForTimeout(2000); // the turn eases to a stop
  const turned = await pointOf(road);
  expect(turned === null || Math.abs(turned[0] - from[0]) > 1).toBe(true);
  const [, at] = await roadInView();
  await page.mouse.move(...at);
  await page.mouse.down();
  await page.mouse.move(at[0] + 2, at[1]);
  await page.mouse.up();
  await expect(page.locator('.dis')).toHaveCount(1);
  expect(errors).toEqual([]);
});

/** How many homes the New Run town line counts. */
const homesNow = async (page: Page) => Number(/(\d+) homes/.exec((await page.locator('.townline').textContent()) ?? '')?.[1]);

test('a second stroke made while the first is still being checked is applied too', async ({ page, request }) => {
  await page.goto('/#/new');
  await expect(page.locator('.townline')).toContainText('buildings mix');
  const map = await mapFor(request, page, await page.getByLabel('Street plan').inputValue());
  const canvas = page.locator('canvas.mapcanvas');
  await expect(canvas).toHaveAttribute('data-ready', '1');
  const tool = (group: string, name: string) => page.getByRole('group', { name: group }).getByRole('button', { name, exact: true });
  await tool('Tool', 'Edit map').click();
  await tool('Build', 'Home').click();
  // two empty tiles beside a road, in view
  const spots: [number, number][] = [];
  for (let t = 0; t < map.tiles.length && spots.length < 2; t++) {
    const empty = map.tiles[t] !== ROAD && !map.places.some((p) => p.building === t);
    const besideRoad = [t - 1, t + 1, t - map.width, t + map.width].some((n) => map.tiles[n] === ROAD);
    if (!empty || !besideRoad) continue;
    const p = await canvas.evaluate((c, i) => {
      const q = (c as HTMLCanvasElement & { townPoint: (t: number) => [number, number] | null }).townPoint(i);
      const r = c.parentElement!.getBoundingClientRect();
      return q && ([r.x + q[0], r.y + q[1]] as [number, number]);
    }, t);
    if (p) spots.push(p);
  }
  if (spots.length < 2) throw new Error('no two empty tiles in view');
  const homes = await homesNow(page);
  // the simulator answers slowly, so the second click lands while the first is still being checked
  await page.route('**/api/map/preview', async (route) => {
    await new Promise((r) => setTimeout(r, 1200));
    await route.continue();
  });
  await page.mouse.click(...spots[0]);
  await page.mouse.click(...spots[1]);
  await expect(page.locator('.townline')).toContainText('2 hand edits', { timeout: 10_000 });
  expect(await homesNow(page)).toBe(homes + 2);
  // each stroke is its own step back
  await page.unroute('**/api/map/preview');
  await page.getByRole('button', { name: 'Undo' }).click();
  await expect(page.locator('.townline')).toContainText('1 hand edit.');
});

test('the map can be edited from the keyboard', async ({ page, request }) => {
  await page.goto('/#/new');
  await expect(page.locator('.townline')).toContainText('buildings mix');
  const map = await mapFor(request, page, await page.getByLabel('Street plan').inputValue());
  const canvas = page.locator('canvas.mapcanvas');
  await expect(canvas).toHaveAttribute('data-ready', '1');
  const tool = (group: string, name: string) => page.getByRole('group', { name: group }).getByRole('button', { name, exact: true });
  await tool('Tool', 'Edit map').click();
  // the home nearest the middle, where the keyboard cursor starts
  const [cx, cy] = [Math.floor(map.width / 2), Math.floor(map.height / 2)];
  const far = (t: number) => Math.abs((t % map.width) - cx) + Math.abs(Math.floor(t / map.width) - cy);
  const home = map.places.filter((p) => p.kind === 'home').sort((a, b) => far(a.building) - far(b.building))[0].building;
  const [dx, dy] = [(home % map.width) - cx, Math.floor(home / map.width) - cy];
  const homes = await homesNow(page);
  await canvas.focus();
  for (let k = 0; k < Math.abs(dx); k++) await page.keyboard.press(dx > 0 ? 'ArrowRight' : 'ArrowLeft');
  for (let k = 0; k < Math.abs(dy); k++) await page.keyboard.press(dy > 0 ? 'ArrowDown' : 'ArrowUp');
  // no build tool: Enter lifts the tile and opens its picker, focus on its first choice
  await page.keyboard.press('Enter');
  const picker = page.getByRole('group', { name: 'Change this tile to' });
  await expect(picker.getByRole('button', { name: 'Home' })).toHaveAttribute('aria-pressed', 'true');
  await expect(picker.getByRole('button', { name: 'Home' })).toBeFocused();
  await page.keyboard.press('Tab');
  await page.keyboard.press('Enter'); // Shop
  await expect(page.locator('.townline')).toContainText('1 hand edit.');
  expect(await homesNow(page)).toBe(homes - 1);
  await page.getByRole('button', { name: 'Undo' }).click();
  await expect(page.locator('.townline')).not.toContainText('hand edit');
  // with a build tool held, Enter paints the tile under the cursor, which stays where it was
  await tool('Build', 'Shop').click();
  await canvas.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('.toast')).toHaveText('1 tile changed.');
  await expect(page.locator('.townline')).toContainText('1 hand edit.');
  expect(await homesNow(page)).toBe(homes - 1);
});

test('a run on a hand-built town shows that town in the Viewer', async ({ page, request }) => {
  // A short dead-end road painted out from town2's edge into empty ground, homes along one side.
  const base: MapView = await (await request.get(`${API}/map?layout=town2&seed=1`)).json();
  const W = base.width;
  const at = (x: number, y: number) => (x < 0 || y < 0 || x >= W || y >= base.height ? -1 : base.tiles[y * W + x]);
  let spur: { road: number[]; homes: number[] } | null = null;
  for (let i = 0; i < base.tiles.length && !spur; i++) {
    const x = i % W;
    const y = Math.floor(i / W);
    if (at(x, y) !== ROAD) continue;
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const clear = [1, 2, 3, 4].every((k) => at(x + dx * k, y + dy * k) === 0) && [1, 2, 3].every((k) => at(x + dx * k + dy, y + dy * k + dx) === 0);
      if (!clear) continue;
      spur = { road: [1, 2, 3].map((k) => (y + dy * k) * W + x + dx * k), homes: [1, 2, 3].map((k) => (y + dy * k + dx) * W + x + dx * k + dy) };
      break;
    }
  }
  if (!spur) throw new Error('no empty ground beside a road');
  const edits = [...spur.road.map((tile) => ({ tile, kind: 'road' })), ...spur.homes.map((tile) => ({ tile, kind: 'home' }))];

  // A roadblock on the first named street where it leaves the roads in one piece.
  const built: CityMap = await (await request.post(`${API}/map/preview`, { data: { layout: 'town2', seed: 1, edits } })).json();
  let runId: string | null = null;
  for (const s of built.streets ?? []) {
    const response = await request.post(`${API}/runs`, {
      data: {
        name: 'Hand-built town',
        seed: 1,
        map_layout: 'town2',
        map_seed: 1,
        map_edits: edits,
        ticks: 8,
        distance_rule: true,
        disruptions: [{ kind: 'roadblock', tiles: [s.tiles[Math.floor(s.tiles.length / 2)]], severity: 0.8, start_tick: 0, duration: 8 }],
      },
    });
    if (response.status() === 202) {
      runId = (await response.json()).run_id;
      break;
    }
  }
  if (!runId) throw new Error('no roadblock the town accepts');
  await expect
    .poll(async () => (await (await request.get(`${API}/runs/${runId}`)).json()).status, { timeout: 60_000 })
    .toBe('complete');

  await page.goto(`/#/runs/${runId}`);
  await expect(page.locator('canvas.mapcanvas[data-ready="1"]')).toBeVisible();
  // the painted homes stand in the 3D town and open as homes
  await clickTile(page, spur.homes[1]);
  await expect(page.locator('.placecard')).toBeVisible();
  await expect(page.locator('.placecard b')).toHaveText('Home');
  await page.keyboard.press('Escape');

  // pointing at the painted road names no street: it belongs to none
  const labels = await page.locator('.callouts').innerText();
  const road = (await Promise.all(spur.road.map(async (t) => ((await inView(page, t)) ? t : null)))).find((t) => t !== null);
  if (road == null) throw new Error('the painted road is hidden');
  const point = await page.locator('canvas.mapcanvas').evaluate((c, t) => {
    const p = (c as HTMLCanvasElement & { townPoint: (t: number) => [number, number] | null }).townPoint(t)!;
    const r = c.parentElement!.getBoundingClientRect();
    return [r.x + p[0], r.y + p[1]];
  }, road);
  await page.mouse.move(point[0], point[1]);
  await page.waitForTimeout(300);
  expect(await page.locator('.callouts').innerText()).toBe(labels);

  // the heat view: where everyone lost steps since day 1, on a dimmed town; the button turns it back off
  const heat = page.getByRole('button', { name: 'Heat', exact: true });
  await heat.click();
  await expect(heat).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByText('Adding up the days…')).toBeHidden({ timeout: 15_000 });
  await page.getByLabel('Map key').click();
  await expect(page.locator('.mapfoot')).toContainText('Steps lost here since day 1 (everyone stuck in traffic)');
  await expect(page.locator('canvas.mapcanvas[data-ready="1"]')).toBeVisible();
  await heat.click();
  await expect(heat).toHaveAttribute('aria-pressed', 'false');
});

test('the look holds offline, upright and quiet', async ({ page }) => {
  const outside: string[] = [];
  page.on('request', (r) => {
    if (!['localhost', '127.0.0.1'].includes(new URL(r.url()).hostname)) outside.push(r.url());
  });
  await page.goto('/#/runs');
  const loaded = await page.evaluate(async () => [
    (await document.fonts.load('500 16px "Host Grotesk"')).length,
    (await document.fonts.load('400 14px "Atkinson Hyperlegible Mono"')).length,
  ]);
  expect(loaded.every((n) => n > 0)).toBe(true);
  await noItalics(page);
  await fits1366(page);
  const link = page.getByRole('navigation', { name: 'Main' }).getByRole('link').first();
  expect(await link.evaluate((e) => getComputedStyle(e).transitionDuration)).not.toBe('0s');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  expect(await link.evaluate((e) => getComputedStyle(e).transitionDuration)).toBe('0s');
  expect(outside).toEqual([]);
});
