import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// The tester's sheet in the vault's uat-task-script, step by step, against the real API.
// Scenario A and B use the free scripted replies, so nothing here spends money.

interface MapView {
  width: number;
  height: number;
  tiles: number[];
  zones: number[];
  places: { place_id: number; building: number; zone: number }[];
}

const ROAD = 1;
const INNER = 0;
const OUTER = 2;
const SCREENS = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'docs', 'screens');

async function mapFor(request: APIRequestContext, seed: number): Promise<MapView> {
  return (await request.get(`http://localhost:8000/api/map?seed=${seed}`)).json();
}

function roadIn(map: MapView, zone: number): number {
  return map.tiles.findIndex((t, i) => t === ROAD && map.zones[i] === zone);
}

/** Two ends of a straight stretch of road in a zone, three tiles apart. */
function stretchIn(map: MapView, zone: number): [number, number] {
  for (let i = 0; i < map.tiles.length; i++) {
    const run = [0, 1, 2, 3].map((k) => i + k);
    const sameRow = run.every((t) => Math.floor(t / map.width) === Math.floor(i / map.width));
    if (sameRow && run.every((t) => map.tiles[t] === ROAD && map.zones[t] === zone)) return [run[0], run[3]];
  }
  throw new Error('no straight road');
}

async function clickTile(page: Page, map: MapView, tile: number) {
  const canvas = page.locator('canvas');
  await canvas.scrollIntoViewIfNeeded();
  const box = await canvas.boundingBox();
  if (!box) throw new Error('no map');
  const x = ((tile % map.width) + 0.5) / map.width;
  const y = (Math.floor(tile / map.width) + 0.5) / map.height;
  await page.mouse.click(box.x + x * box.width, box.y + y * box.height);
}

async function startScenario(request: APIRequestContext, map: MapView, name: string, zone: number) {
  const response = await request.post('http://localhost:8000/api/runs', {
    data: {
      name,
      seed: 1,
      agents: 40,
      ticks: 40,
      decider: 'scripted',
      disruptions: [
        { kind: 'roadblock', tiles: [roadIn(map, zone)], severity: 0.8, start_tick: 4, duration: 20 },
      ],
    },
  });
  expect(response.status()).toBe(202);
}

async function shot(page: Page, name: string) {
  mkdirSync(SCREENS, { recursive: true });
  await page.screenshot({ path: join(SCREENS, `${name}.png`), fullPage: true });
}

test('a tester can finish every task on the sheet', async ({ page, request }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  const firstMap = await mapFor(request, 1);
  await startScenario(request, firstMap, 'Scenario A', INNER);
  await startScenario(request, firstMap, 'Scenario B', OUTER);
  await expect
    .poll(
      async () => {
        const runs: { status: string; name: string | null }[] = await (
          await request.get('http://localhost:8000/api/runs')
        ).json();
        return runs.filter((r) => r.name?.startsWith('Scenario') && r.status === 'complete').length;
      },
      { timeout: 120_000 },
    )
    .toBeGreaterThanOrEqual(2);

  await test.step('1. Find a run, open it, then press New run', async () => {
    await page.goto('/');
    await page.getByRole('button', { name: /Scenario A/ }).first().click();
    await expect(page.getByRole('heading', { name: 'Scenario A' })).toBeVisible();
    await page.getByRole('button', { name: 'New run' }).click();
    await expect(page.getByRole('heading', { name: 'Run setup' })).toBeVisible();
  });

  const map = await mapFor(request, 3);

  await test.step('2. Set the seeds and keep 40 residents', async () => {
    await page.getByRole('textbox', { name: /^Seed/ }).fill('7');
    await page.getByRole('textbox', { name: /^Map seed/ }).fill('3');
    await expect(page.getByRole('textbox', { name: /^Residents/ })).toHaveValue('40');
    await page.waitForTimeout(400);
  });

  await test.step('3. Place a roadblock in the inner city and set its values', async () => {
    await clickTile(page, map, roadIn(map, INNER));
    const row = page.locator('.disruption-list li').first();
    await expect(row).toContainText('Roadblock');
    await expect(row).toContainText('Inner city');
    await row.getByRole('spinbutton', { name: /^Severity/ }).fill('0.8');
    await row.getByRole('spinbutton', { name: /^Start tick/ }).fill('8');
    await row.getByRole('spinbutton', { name: /^Duration/ }).fill('40');
  });

  await test.step('4. Place, edit and remove construction, then close a stretch of road', async () => {
    const place = map.places.find((p) => p.zone === OUTER);
    if (!place) throw new Error('no outer building');
    await clickTile(page, map, place.building);
    const row = page.locator('.disruption-list li').nth(1);
    await expect(row).toContainText('Construction');
    await expect(row).toContainText('Outer suburbs');
    await row.getByRole('spinbutton', { name: /^Duration/ }).fill('20');
    await expect(row.getByRole('spinbutton', { name: /^Duration/ })).toHaveValue('20');
    await row.getByRole('button', { name: 'Remove' }).click();
    await expect(page.locator('.disruption-list li')).toHaveCount(1);

    const [from, to] = stretchIn(map, INNER);
    await page.getByRole('button', { name: 'Close a stretch of road' }).click();
    await expect(page.getByText('Click where the closed stretch of road starts.')).toBeVisible();
    await clickTile(page, map, from);
    await expect(page.getByText('Now click where it ends')).toBeVisible();
    await clickTile(page, map, to);
    const closure = page.locator('.disruption-list li').nth(1);
    await expect(closure).toContainText('Road closure');
    await expect(closure).toContainText('4 road tiles');
    await shot(page, 'setup');
  });

  await test.step('A roadblock can be moved', async () => {
    const row = page.locator('.disruption-list li').first();
    await row.getByRole('button', { name: 'Move', exact: true }).click();
    await expect(page.getByText('Click the new place for this disruption.')).toBeVisible();
    await clickTile(page, map, roadIn(map, OUTER));
    await expect(row).toContainText('Outer suburbs');
    await row.getByRole('button', { name: 'Move', exact: true }).click();
    await clickTile(page, map, roadIn(map, INNER));
    await expect(row).toContainText('Inner city');
  });

  await test.step('5. Choose no AI, press Run and wait for the run to open', async () => {
    await page.getByRole('combobox', { name: /^Who decides/ }).selectOption({ label: 'Distance rule (no AI)' });
    await page.getByRole('textbox', { name: /^Ticks/ }).fill('24');
    const rows = page.locator('.disruption-list li');
    await rows.first().getByRole('spinbutton', { name: /^Duration/ }).fill('12');
    await rows.nth(1).getByRole('spinbutton', { name: /^Start tick/ }).fill('4');
    await rows.nth(1).getByRole('spinbutton', { name: /^Duration/ }).fill('12');
    await page.getByRole('button', { name: 'Run', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Play' })).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText('Tick 0 of 23')).toBeVisible();
  });

  await test.step('7. Play, pause, change the speed, step and use the slider', async () => {
    await page.getByRole('combobox', { name: /^Speed/ }).selectOption('16');
    await page.getByRole('button', { name: 'Play' }).click();
    await expect(page.getByText(/Step ([2-9]|\d\d) of/)).toBeVisible({ timeout: 15_000 });
    await page.getByRole('button', { name: 'Pause' }).click();
    const before = await page.locator('.viewer-status').innerText();
    await page.getByRole('button', { name: 'Step forward' }).click();
    await expect(page.locator('.viewer-status')).not.toHaveText(before);
    await page.getByRole('slider').fill('8');
    await expect(page.getByText('Tick 8 of 23')).toBeVisible();
  });

  await test.step('8. Say which area was most upset', async () => {
    await page.getByRole('slider').fill('12');
    await expect(page.locator('.area-strip li')).toHaveCount(3);
    await expect(page.locator('.area-strip li.strongest')).toContainText('Most upset now');
    await page.waitForTimeout(300);
    await shot(page, 'viewer-area-view');
  });

  const ownRun = await page.locator('.viewer-title h2').innerText();

  await test.step('9 and 10. Open Scenario A, click a resident, see their reactions and memory', async () => {
    await page.getByRole('button', { name: /Scenario A/ }).first().click();
    await expect(page.getByRole('heading', { name: 'Scenario A' })).toBeVisible();
    await page.getByRole('slider').fill('4');
    const first = page.locator('.decision').first();
    await expect(first).toBeVisible({ timeout: 15_000 });
    await expect(first).not.toContainText(/\bA\d+\b/);
    await first.click();
    await expect(page.getByRole('heading', { name: /Resident \d+/ })).toBeVisible();
    await expect(page.getByRole('heading', { name: /Their reactions \(\d+\)/ })).toBeVisible();
    await expect(page.getByRole('heading', { name: /What they remember/ })).toBeVisible();
    await page.getByText('About this resident').click();
    await expect(page.locator('.traits')).toContainText('Age');
    await shot(page, 'viewer-resident');
  });

  await test.step('A resident can also be picked by clicking them on the map', async () => {
    await page.getByRole('button', { name: 'Close', exact: true }).click();
    await expect(page.getByRole('heading', { name: /Resident \d+/ })).toHaveCount(0);
    // At night everyone is at home, so a resident's tile is known from the API.
    await page.getByRole('slider').fill('3');
    const runs: { run_id: string; name: string | null }[] = await (
      await request.get('http://localhost:8000/api/runs')
    ).json();
    const scenario = runs.find((r) => r.name === 'Scenario A');
    const agents: { place_id: number }[] = await (
      await request.get(`http://localhost:8000/api/runs/${scenario?.run_id}/agents/3`)
    ).json();
    const home = firstMap.places.find((p) => p.place_id === agents[0].place_id);
    if (!home) throw new Error('no home');
    await page.waitForTimeout(500);
    await clickTile(page, firstMap, home.building);
    await expect(page.getByRole('heading', { name: /Resident \d+/ })).toBeVisible();
  });

  await test.step('11. Compare Scenario A and B, overall and by area', async () => {
    await page.getByRole('button', { name: 'Compare', exact: true }).click();
    await page.getByRole('checkbox', { name: /Scenario A/ }).first().check();
    await page.getByRole('checkbox', { name: /Scenario B/ }).first().check();
    await expect(page.locator('.compare-verdict')).toContainText('Overall');
    await expect(page.locator('.compare-table tbody tr')).toHaveCount(4);
    await expect(page.locator('.compare-charts figure')).toHaveCount(4);
    await page.waitForTimeout(300);
    await shot(page, 'compare');
  });

  await test.step('12. Reuse the settings of the run from step 5', async () => {
    await page.getByRole('button', { name: ownRun }).first().click();
    await page.getByRole('button', { name: 'Reuse settings' }).click();
    await expect(page.getByRole('textbox', { name: /^Seed/ })).toHaveValue('7');
    await expect(page.getByRole('textbox', { name: /^Map seed/ })).toHaveValue('3');
    await expect(page.locator('.disruption-list li')).toHaveCount(2);
    await expect(page.locator('.disruption-list li').nth(1)).toContainText('Road closure');
  });

  await test.step('6 and 13. See its progress while it runs, then stop it', async () => {
    await page.getByRole('textbox', { name: /^Ticks/ }).fill('480');
    await page.getByRole('button', { name: 'Run', exact: true }).click();
    await expect(page.getByText(/of 480 ticks done/)).toBeVisible({ timeout: 30_000 });
    await shot(page, 'progress');
    // The run lives on the server: leaving the page does not touch it.
    await page.reload();
    await expect(page.locator('.run-item .status', { hasText: 'Running' })).toBeVisible();
    await page.locator('.run-item', { hasText: 'Running' }).click();
    await page.getByRole('button', { name: 'Stop run' }).click();
    await expect(page.getByText(/This run was stopped after \d+ of 480 ticks/)).toBeVisible({ timeout: 60_000 });
    await expect(page.locator('.run-item.selected .status')).toHaveText('Stopped');
    await shot(page, 'viewer-stopped');
  });

  await test.step('14. Export a run and read the file', async () => {
    // Fetches what the link points to: the browser's own save step is left to the dry run.
    const link = page.getByRole('link', { name: 'Export data' });
    await expect(link).toHaveAttribute('download', '');
    const response = await page.request.get((await link.getAttribute('href')) ?? '');
    expect(response.status()).toBe(200);
    expect(response.headers()['content-disposition']).toMatch(/attachment; filename=".+\.zip"/);
    expect((await response.body()).subarray(0, 2).toString()).toBe('PK');
  });

  await test.step('A run can be named from the viewer and keeps the name', async () => {
    await page.getByRole('button', { name: 'Name this run' }).click();
    await page.getByRole('textbox', { name: 'Run name' }).fill('Stopped example');
    await page.getByRole('button', { name: 'Save name' }).click();
    await expect(page.getByRole('heading', { name: 'Stopped example' })).toBeVisible();
    await expect(page.locator('.run-item.selected .run-name')).toHaveText('Stopped example');
  });

  expect(errors).toEqual([]);
});
