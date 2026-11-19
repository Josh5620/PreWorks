# Frontend Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the four screens (Runs, New Run, Viewer, Compare) and the map drawing in the Planning green / Masterplan Board system, so a judge sees at a glance where people lose time and get upset, and why in their own words, on both the old grid town and the new irregular town.

**Architecture:** Look-only redesign inside `frontend/src/`. Tasks 1 to 7 restyle the system and rebuild the four layouts on today's grid town and never read `block`. After the engine session's first commit lands (layout data, `GET /api/map?layout=town2`, `map.layout` in run configs), Tasks 8 to 12 switch new runs to the new town and replace the map painter with a per-road-tile renderer (smooth roads, roundabouts, building variants, filled lots, names, street heat, home glow) that draws grid-town runs too. Pure logic goes in small modules tested by Playwright tests that need no browser.

**Tech Stack:** React 18, Vite 5, TypeScript 5 (strict), canvas 2D for maps, SVG for charts, Playwright 1.49 (Edge) for the walk-through and the logic tests, `@fontsource/public-sans` 5.3.0 and `@fontsource/literata` 5.3.0.

**Spec:** `docs/superpowers/specs/2026-11-18-redesign-and-town-design.md` (Piece 1, the frontend rows of the decisions table, the shared contract, calls 1, 3 and 4). Visual direction: `PRODUCT.md`, `.impeccable/surfaces/frontend-src-pages-viewerpage-tsx.md` and `.impeccable/mocks/decision/model-pick.html` (local; its colours and fonts are superseded by this plan).

## Global Constraints

- Scope: `frontend/` only. No backend files. Never edit `frontend/src/generated/types.ts` by hand; the engine session regenerates it.
- Look only: no screen loses a feature or changes its order of steps. The Viewer keeps playback, jumps to disruptions and the worst moment, the decisions panel, resident detail, live follow and stop; Runs keeps rename, reuse and compare picks; New Run keeps every setting and check; Compare keeps the differ warning.
- Fonts: **Public Sans** for the interface, **Literata, upright** for residents' own words, both served from `node_modules` (no network). **No italics anywhere.**
- Colours (exact): top bar `#1E2B24`, map ground `#EEF1EC`, hairlines `#D7DED8`, ink `#1E2B24`, action green `#2E6B4F`, light action on the dark bar `#7FB89A`, parks `#C7DDBF`, trees `#4E7F57`, roofs `#B5643F` / `#6B7461` / `#9B7B5C`. Upset scale calm to very upset `#F6E7B8`, `#EDB35C`, `#D6652E`, `#A6261C`.
- Builder-chosen tokens (fixed here): paper `#FFFFFF`, ink-2 `#4F5E55`, ink-3 `#66736B` (4.97:1 on white), roads `#FFFFFF`, office roofs `#C9CFCB`, shop roofs `#D9D2C5`, home gardens `#D9E6D2`, yards `#E3E7E2`, traffic cars `#A3ABA5`. Disruption sign colours stay as today (`--orange #f28c00`, `--yellow #ffd200`, `--red #d3202f`, `--ended #9aa3af`) but only on the signs; warm colours on the map ground mean upset only.
- System: one spacing rhythm (4, 8, 12, 16, 24, 32 px), 1 px hairlines, 6 px corners, one filled action button per view, top bar 56 px.
- Motion: transitions 140 ms `cubic-bezier(0.2, 0, 0, 1)` on colour, background, border, opacity only; moving residents are the main motion; `prefers-reduced-motion: reduce` sets every transition and animation to 0 s.
- Product name stays "Agent sandbox". The main number keeps the name "Disruption index". Plain everyday words on screen. No country-specific cues.
- Show only what the run worked out: home glow from residents' burden, street heat from the run's frames, worst moments from the run's index.
- `block` is never used for drawing or for finding places on the map.
- Hooks the walk-through relies on stay: `canvas.mapcanvas[data-grid]`, `.readout`, `.statusrow`, `button.runplate`, `.panel`, `.panel .entry`, `.panel h2`, `.traits`, `.dis`, `button.head`, `.hintsign`, `table.data` (Runs and Compare), Runs rows as `tr`, regions "The town now", "Verdict", "Playback", groups "Tool" and "Speed", slider "Timeline of the disruption index", the band link "Export data".
- Judged at 1366 px and up: no horizontal page scroll at 1366 × 768.
- No paid AI runs, no API keys: the walk-through uses scripted replies and the distance rule only.
- Git: commit on this session's branch only; never push, never touch `main`; first line says what changed; no `Co-Authored-By` or any Claude attribution.

## Review Focus

1. **Old grid-town runs** (31 × 21, the 41 × 31 "Large" grid, and pre-6-Nov runs with no `block`, which used 5) must still open, replay and compare, drawn by the new renderer. Pinned by Task 2 (`fetchMapFor` sends the grid's own query), Task 9 (`the grid town is drawn from its road tiles alone`) and Task 13 Step 2 (manual check on `data/sandbox.db`).
2. **Offline demo**: no request leaves localhost and both fonts really load. Pinned by Task 1 (`the look holds offline, upright and quiet`).
3. **1366 px laptops**: the side columns of Runs, Viewer, New Run and Compare fit without horizontal scroll. Pinned by `fits1366(page)` in Tasks 2, 3, 6 and 7.
4. **Runs with no words or no worst moment yet** (distance rule, still running, peak on a night tick): previews and callouts say so in plain words instead of showing empty boxes or a wrong tick. Pinned by Task 2 (distance-rule and running previews), Task 4 (`latestQuote` returns null), Task 11 (`heatTick` of a night tick).
5. **Reduced motion** settings are respected. Pinned by Task 1.

---

## File map

| File | Responsibility | Tasks |
|---|---|---|
| `src/styles/tokens.css` | Planning green tokens, type, motion | 1 |
| `src/styles/base.css`, `ui.css` | Base type, no italics, kit components, top bar | 1 |
| `src/styles/runs.css`, `viewer.css`, `newrun.css`, `compare.css` | Screen layouts | 2, 3, 6, 7 |
| `src/main.tsx` | Font imports, canvas fonts ready before first paint | 1 |
| `src/lib/colour.ts` | Token reader, upset colours, Compare run slots | 1 |
| `src/lib/upset.ts` (new, pure) | `upsetStep`, `homeUpsetOf`, `peakOf`, `worstHome`, `streetHeat`, `heatStep`, `heatTick` | 1, 2, 4, 11 |
| `src/lib/peek.ts` (new) | `useWorstMoment`, `mostUpsetQuote` | 2, 11 |
| `src/ui/MiniTown.tsx` (new) | Small town at a run's worst moment | 2 |
| `src/runs/RunPreview.tsx` (new) | Runs page preview | 2 |
| `src/viewer/DisruptionList.tsx` (new) | Viewer side-column disruptions | 3, 12 |
| `src/viewer/useResident.ts` (new) | One resident's detail, shared by panel and callout | 4 |
| `src/lib/roads.ts` (new, pure) | Road chains and roundabouts from road tiles | 9 |
| `src/lib/lots.ts` (new, pure) | `hash32`, `variantOf`, `lotsOf`, `terraceRuns` | 10 |
| `src/lib/buildings.ts` (new) | Canvas painters for building variants and lots | 10 |
| `src/lib/names.ts` (new, pure) | Street and place names, disruption titles | 12 |
| `src/lib/town.ts` | Map painter (`drawTown`, areas, signs, names) | 2, 4, 9, 10, 11, 12 |
| `src/lib/draw.ts` | Sign painters, `callout` | 4 |
| `src/api.ts` | Layout helpers, map fetch per layout, request shape | 2, 8, 12 |
| `e2e/tasks.spec.ts` | UAT walk-through | every task |
| `e2e/logic.spec.ts` (new) | Logic tests (no browser; run by `npm run e2e`) | 1, 2, 4, 7, 8, 9, 10, 11, 12 |

`e2e/logic.spec.ts` builds small maps with one helper, defined in Task 1 and reused:

```ts
const API = 'http://localhost:8000/api';
/** '#' road, 'B' building (a home unless kinds says otherwise), '.' empty. Place ids follow reading order;
 *  each place's entrances are its 4-neighbour road tiles; block is 0. */
function town(rows: string[], kinds: Place['kind'][] = []): CityMap
```

---

## Before the handoff (Tasks 1 to 7)

### Task 1: Design system, fonts and top bar

**Files:**
- Modify: `frontend/package.json`, `frontend/src/main.tsx`, `src/styles/tokens.css`, `src/styles/base.css`, `src/styles/ui.css`, `src/ui/Band.tsx`, `src/lib/colour.ts`, `src/lib/town.ts:palette`, `src/viewer/TimeBar.tsx` (index colours), `src/viewer/ResidentsPanel.tsx` (dot and chart colours), `src/viewer/Popovers.tsx` (key swatches), `src/compare/CompareChart.tsx` (`--navy`), `src/styles/viewer.css` (`.voice`)
- Create: `src/lib/upset.ts`, `e2e/logic.spec.ts`
- Test: `e2e/tasks.spec.ts`, `e2e/logic.spec.ts`

**Interfaces:**
- Produces: tokens `--bar --ink --ink-2 --ink-3 --paper --ground --hair --action --action-on-bar --road --park --tree --roof-1 --roof-2 --roof-3 --flat-1 --flat-2 --garden --yard --car --u1 --u2 --u3 --u4 --run-1..--run-4 --ui --voice --mono --dur --ease --band-h --side-w`; `upsetStep(v: number): 0 | 1 | 2 | 3 | 4` in `lib/upset.ts`; `upsetColour(v: number): string`, `upsetRamp(): string[]`, `stepColour(step: 1 | 2 | 3 | 4): string` in `lib/colour.ts`; e2e helpers `noItalics(page: Page): Promise<void>` and `fits1366(page: Page): Promise<void>`.

- [x] **Step 1: Write the failing tests**

`e2e/logic.spec.ts` (new; also holds the `town()` helper from the file map):

```ts
test('upsetStep bins upset into none and four steps', () => {
  expect([0, 0.19, 0.2, 0.39, 0.4, 0.6, 0.8, 1].map(upsetStep)).toEqual([0, 0, 1, 1, 2, 3, 4, 4]);
});
```

`e2e/tasks.spec.ts`: add the helpers, call `noItalics(page)` inside `shot()`, and add a second test after the walk-through:

```ts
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

test('the look holds offline, upright and quiet', async ({ page }) => {
  const outside: string[] = [];
  page.on('request', (r) => {
    if (!['localhost', '127.0.0.1'].includes(new URL(r.url()).hostname)) outside.push(r.url());
  });
  await page.goto('/#/runs');
  const loaded = await page.evaluate(async () => [
    (await document.fonts.load('600 14px "Public Sans"')).length,
    (await document.fonts.load('400 16px Literata')).length,
  ]);
  expect(loaded.every((n) => n > 0)).toBe(true);
  await noItalics(page);
  const link = page.getByRole('navigation', { name: 'Main' }).getByRole('link').first();
  expect(await link.evaluate((e) => getComputedStyle(e).transitionDuration)).not.toBe('0s');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  expect(await link.evaluate((e) => getComputedStyle(e).transitionDuration)).toBe('0s');
  expect(outside).toEqual([]);
});
```

- [x] **Step 2: Run them to see them fail**

Run: `npx playwright test logic look`
Expected: FAIL (`upsetStep` not found; Literata loads 0 faces).

- [x] **Step 3: Swap the fonts**

`npm uninstall @fontsource-variable/familjen-grotesk @fontsource/brygada-1918 @fontsource/fragment-mono` then `npm install --save-exact @fontsource/public-sans@5.3.0 @fontsource/literata@5.3.0`. In `main.tsx` import `@fontsource/public-sans/{400,500,600,700}.css` and `@fontsource/literata/{400,500}.css` (normal style only), and render only after `Promise.all(['600 12px "Public Sans"', '400 13px Literata'].map((f) => document.fonts.load(f))).catch(() => {})` settles, so canvas text never draws in a fallback face.

- [x] **Step 4: Rewrite the tokens and base**

`tokens.css`: the exact values in Global Constraints; `--ui: 'Public Sans', 'Segoe UI', system-ui, sans-serif`; `--voice: 'Literata', Georgia, serif`; `--mono: var(--ui)` (numbers use `font-variant-numeric: tabular-nums` via `.num`/`.mono`); `--dur: 140ms; --ease: cubic-bezier(0.2, 0, 0, 1)`; `--band-h: 56px`; `--side-w: clamp(360px, 28vw, 420px)`; `--run-1: #1E2B24; --run-2: #2E6B4F; --run-3: #9B7B5C; --run-4: #6B7461`. Delete `--navy*`, `--m1..--m7`, `--b-*`, `--lane`, `--wash*`. `base.css`: body `400 14px/1.45 var(--ui)` on `--paper`; `i, em, cite, dfn, var, address { font-style: normal }`; `font-synthesis: none` on `html`; focus ring `2px solid var(--action)`. `ui.css`: restyle every kit component with the tokens (6 px corners, 1 px `--hair` borders, `.btn.primary` filled `--action` with white text, other buttons outlined); transitions use `var(--dur) var(--ease)` on colour, background, border-color and opacity only; keep the existing reduced-motion block and widen it to `*, *::before, *::after { transition-duration: 0s !important; animation-duration: 0s !important; }`. `viewer.css .voice`: `400 16px/1.45 var(--voice)`, upright. Replace every `var(--navy)` / `token('--navy')` with `--ink` (lines and text) or `--action` (selection, now-line, focus).

- [x] **Step 5: Top bar**

`Band.tsx` markup unchanged; `.band` is `--bar` at `--band-h`, brand white 600 16px, nav links `#FFFFFF` at 70 % opacity fading in `var(--dur) var(--ease)` on hover, the active link full white with a 3 px `--action-on-bar` underline. `.onnavy` (Export) becomes the bar's one filled button: background `--action-on-bar`, text `--ink`.

- [x] **Step 6: Upset colours**

`lib/upset.ts`: `upsetStep` bins `<0.2 → 0`, `<0.4 → 1`, `<0.6 → 2`, `<0.8 → 3`, else `4`. `lib/colour.ts`: delete `magenta`, `magentaStep`, `dotColour`, `magentaRamp`; add `upsetColour(v)` (linear blend across `--u1..--u4` for v in 0 to 1), `upsetRamp()` (the four tokens), `stepColour(step)` (`token('--u' + step)`); `RUN_SLOTS` names become `'ink, solid line'`, `'green, dashed line'`, `'brown, dotted line'`, `'grey, dash-dot line'`. Callers: `town.ts` home shading uses `upsetStep`/`stepColour` (fill alpha `0.3 + 0.12 × step`), `ResidentsPanel` entry dots use `upsetColour`, its burden line uses `--u4`, `TimeBar` index line `--ink` with area fill `--u2` at 0.18, the stats ramp and `MapKey` use `upsetRamp()`. `palette()` kinds: home `--roof-1`, work `--flat-1`, shop `--flat-2`, civic `--roof-2`, park `--park`, tree `--tree`; ground `--ground`, road `--road`.

- [x] **Step 7: Run the checks**

Run: `npx tsc -b --noEmit` → no output. `npm run build` → "built in". `grep -rnE "\-\-navy|--m[1-7]\b|magenta|italic|Brygada|Familjen|Fragment" frontend/src` → nothing. `npm run e2e` → 3 passed.

- [x] **Step 8: Commit on this session's branch**

```bash
git add frontend/package.json frontend/package-lock.json frontend/src frontend/e2e
git commit -m "Set the Planning green system, local Public Sans and Literata, and the new top bar"
```

---

### Task 2: Runs page as list + preview, older runs toggle

**Files:**
- Modify: `src/api.ts` (layout helpers, `fetchMap` query), `src/lib/town.ts` (`drawTown` options), `src/viewer/MapStage.tsx` and `src/newrun/EditorMap.tsx` (new `drawTown` call), `src/lib/words.ts` (`quoteOf`), `src/lib/upset.ts`, `src/pages/RunsPage.tsx`, `src/styles/runs.css`
- Create: `src/lib/peek.ts`, `src/ui/MiniTown.tsx`, `src/runs/RunPreview.tsx`
- Test: `e2e/logic.spec.ts`, `e2e/tasks.spec.ts`

**Interfaces:**
- Consumes: `upsetStep`, `stepColour` (Task 1).
- Produces:
  - `api.ts`: `RunConfig.map` gains `layout?: string`; `CURRENT_LAYOUT: string = 'grid'`; `layoutOf(config: RunConfig): string` (`config.map?.layout ?? 'grid'`); `isOldTown(config: RunConfig): boolean` (`layoutOf(config) !== CURRENT_LAYOUT`); `fetchMapFor(config: RunConfig): Promise<CityMap>`; `fetchMap(...)` now also sends `&layout=grid`.
  - `lib/upset.ts`: `homeUpsetOf(agents: AgentState[], homes: Map<number, number>): Map<number, number>` (place id → highest burden of anyone living there); `peakOf(series: [number, number][]): number | null` (tick of the first maximum).
  - `lib/words.ts`: `quoteOf(d: DecisionEntry): string | null` (the utterance, else a reflection's rationale, else null).
  - `lib/town.ts`: `interface TownOpts { homeUpset?: Map<number, number> }`; `drawTown(ctx, map, v, w, h, P, opts?: TownOpts): void` (replaces the `shade` callback).
  - `lib/peek.ts`: `interface WorstMoment { map: CityMap; tick: number | null; agents: AgentState[] | null; homes: Map<number, number> | null }`; `useWorstMoment(runId: string | null, config: RunConfig | null, peak: number | null): WorstMoment | null`; `mostUpsetQuote(runId: string, peak: number): Promise<{ agentId: number; text: string; tick: number } | null>`.
  - `ui/MiniTown.tsx`: `MiniTown({ moment, disruptions, label }: { moment: WorstMoment; disruptions: ConfigDisruption[]; label: string })`, rendering `div.minitown > canvas[role=img][data-tick]`.
  - `runs/RunPreview.tsx`: `RunPreview({ run, series }: { run: RunListItem; series: [number, number][] | null })`, a `section` labelled "Run preview".

- [x] **Step 1: Write the failing tests**

`e2e/logic.spec.ts`:

```ts
test('layoutOf reads map.layout and means grid when absent', () => {
  expect(layoutOf({})).toBe('grid');
  expect(layoutOf({ map: { layout: 'town2' } })).toBe('town2');
  expect(isOldTown({})).toBe(false); // flips in Task 8
});
test('peakOf is the first highest tick', () => {
  expect(peakOf([[0, 1], [1, 5], [2, 5]])).toBe(1);
  expect(peakOf([])).toBeNull();
});
test('homeUpsetOf keeps the most upset person per home', () => {
  const a = (agent_id: number, burden: number) => ({ agent_id, burden, place_id: 10, lost: 0, travelled: false });
  expect(homeUpsetOf([a(0, 0.3), a(1, 0.7)], new Map([[0, 10], [1, 10]])).get(10)).toBe(0.7);
});
```

`e2e/tasks.spec.ts`: add `peakTick(request, name): Promise<number>` (finds the run by name in `/api/runs`, reads `/index`, returns the first highest tick). In step 1, before `shot(page, 'runs')`:

```ts
await page.locator('tr', { hasText: 'Scenario A' }).locator('.statuscell').click();
const preview = page.getByRole('region', { name: 'Run preview' });
await expect(preview).toContainText('Scenario A');
await expect(preview.locator('.minitown canvas')).toHaveAttribute('data-tick', String(await peakTick(request, 'Scenario A')));
await expect(preview.getByRole('link', { name: 'Open' })).toBeVisible();
await fits1366(page);
```

In step 12, after returning to Runs: click the own run's `.statuscell` and `expect(preview).toContainText('used the distance rule, so residents said nothing')`. In steps 6 and 13, after `row` is found: click its `.statuscell`, then `expect(preview).toContainText('Still running')` and `expect(preview.getByRole('link', { name: 'Watch' })).toBeVisible()`.

- [x] **Step 2: Run them to see them fail**

Run: `npx playwright test logic` → FAIL (`layoutOf` not exported). `npm run e2e` → FAIL at "Run preview".

- [x] **Step 3: Layout helpers in `api.ts`**

`fetchMapFor`: grid → `fetchMap(mapSeedOf(c), c.map?.width ?? DEFAULT_MAP_WIDTH, c.map?.height ?? DEFAULT_MAP_HEIGHT, c.map?.block ?? OLD_MAP_BLOCK)`; any other layout → `/api/map?layout=<layout>`. Keep one promise per URL in a module `Map<string, Promise<CityMap>>`, deleting the entry when it rejects. `ViewerPage` switches to `fetchMapFor(run.config)`.

- [x] **Step 4: Pure helpers and the `drawTown` options**

`homeUpsetOf`, `peakOf` in `lib/upset.ts`; `quoteOf` in `lib/words.ts`. Move the home-upset loop out of `MapStage` into `homeUpsetOf` and pass `{ homeUpset }` to `drawTown`; `EditorMap` passes no options.

- [x] **Step 5: `useWorstMoment`, `mostUpsetQuote` and `MiniTown`**

`useWorstMoment` loads the map with `fetchMapFor`, and when `peak` is not null the agents at `peak` and the agents at tick 3 for homes (a resident's home is where they are on the first night, as the Viewer does; skip when the run has fewer than 4 ticks). `mostUpsetQuote` reads decisions from `peak` back to `max(0, peak − 8)` and stops at the first tick with any `quoteOf` text, returning that tick's entry with the highest `upset_raw`. `MiniTown` sizes its canvas to its box at the map's aspect ratio, uses `fitView` with 8 px insets, draws `drawTown` with `homeUpsetOf(agents, homes)` and the signs of disruptions active at `tick`, and sets `data-tick` to `tick ?? ''`.

- [x] **Step 6: Runs layout**

`RunsPage`: grid `minmax(0, 1fr) clamp(380px, 34vw, 480px)`, list card left, `RunPreview` right (sticky top 16 px). The list stays `table.data` with columns: pick, Run (name link, then a facts line: decider, disruption sign icons, residents, days, residents seed, map), Status (`.statuscell`), Worst, actions (Open/Watch, rename, reuse). Keep the whole index series per finished run (`Record<string, [number, number][]>`) instead of the max; Worst and sorting read `Math.round(max)`. `preview` state: the clicked row (`onClick` on `tr`, ignoring clicks on links, buttons and inputs) or a focused row (`onFocusCapture`), defaulting to the newest complete run, else the first row; the previewed row gets `aria-current="true"`. Rows whose `isOldTown(r.config)` are hidden unless a `Switch` labelled "Show older runs" (off by default, shown only when such runs exist) is on, and carry a `span.tag` "old town" after the name. "New run" in the page head is an outlined button; the preview's Open is the page's filled one.

- [x] **Step 7: `RunPreview`**

Title (`h2`, the run label, not a link), facts, `MiniTown` captioned "Worst moment: {tickLabel(peak)} · index {n} of 100", an index sparkline (SVG 100 % × 56 px, `--ink` line 1.5 px, `--u2` area at 0.18, `--u4` dot on the peak), then the quote: `.voice` Literata quote with "Resident {id}, {tickLabel}" under it; for a distance-rule run "This run used the distance rule, so residents said nothing."; when no quote is found "No resident spoke around the worst moment."; for a running or pending run "Still running: the worst moment shows once it finishes." with a plain town. Then the filled Open link (`Watch` while live).

- [x] **Step 8: Run the checks**

Run: `npx tsc -b --noEmit` → no output. `npm run build` → "built in". `npm run e2e` → all passed. Browser: Runs at 1366 and 1440 wide, preview swaps on click and on Tab.

- [x] **Step 9: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Rebuild Runs as a list with a preview of each run's worst moment and hide older runs behind a toggle"
```

---

### Task 3: Viewer as map + side column, opening on the worst moment

**Files:**
- Modify: `src/pages/ViewerPage.tsx`, `src/viewer/TimeBar.tsx`, `src/viewer/ResidentsPanel.tsx` (heading words), `src/styles/viewer.css`
- Create: `src/viewer/DisruptionList.tsx`
- Test: `e2e/tasks.spec.ts`

**Interfaces:**
- Produces: `DisruptionList({ map, disruptions, tick, done, onJump }: { map: CityMap; disruptions: ConfigDisruption[]; tick: number; done: number; onJump: (tick: number) => void })`, a `section` labelled "Disruptions"; each item a button with the aria-label the TimeBar chips used (`Jump to when the {kind} starts, {tick label}`), disabled while `start_tick >= done`.

- [x] **Step 1: Write the failing test**

In `e2e/tasks.spec.ts`: replace "What residents decided" with "What residents said" and "Back to what residents decided" with "Back to what residents said". In step 8 add:

```ts
await expect(page.getByRole('region', { name: 'The town now' })).toContainText('How upset the whole town is');
await expect(page.getByRole('region', { name: 'Disruptions' }).getByRole('button')).toHaveCount(2);
await fits1366(page);
```

At the start of step 9, after the run plate shows "Scenario A":

```ts
const peakA = await peakTick(request, 'Scenario A');
await expect(page.locator('.readout')).toContainText(`Quarter-day ${peakA + 1} of`);
await page.getByRole('button', { name: 'Play' }).click();
await expect(page.locator('.readout')).toContainText('Quarter-day 1 of');
await page.getByRole('button', { name: 'Pause' }).click();
```

- [x] **Step 2: Run it to see it fail**

Run: `npm run e2e` → FAIL at "How upset the whole town is".

- [x] **Step 3: Layout**

`.stage` becomes a grid: columns `minmax(0, 1fr) var(--side-w)`, rows `minmax(0, 1fr) auto`, height `calc(100vh - var(--band-h))`. Left top: `.mapcell` (position relative) holding `MapStage` and the stats column; left bottom: `TimeBar` in flow; right, spanning both rows: `DisruptionList` (max height 30 %, scrolls) then `ResidentsPanel` (fills the rest, scrolls). The stats column is `section.statcol[aria-label="The town now"]`, 200 px wide, floating top-left in `.mapcell`: Disruption index (700 28px tabular) with the line "How upset the whole town is, 0 to 100. Higher is worse." in 12 px `--ink-3`, upset residents, on the move, traffic only (when any), the day and phase, the upset ramp, and the Map key button. `MapStage` insets: `{ top: 16, right: 16, bottom: 16, left: statcol width + 32 }`; drop the measured top/bar/panel insets.

- [x] **Step 4: Disruptions in the side column**

`DisruptionList` rows: sign icon, `KIND_LABELS[kind]`, "Day a to b" (`dayOf(start)` to `dayOf(start + duration − 1)`), and a state word: "Not started", "On now" or "Ended" at `tick`. `TimeBar` drops its disruption chips and keeps the worst-moment chip, the readout and the disruption strips in the chart.

- [x] **Step 5: Open paused on the worst moment**

In `ViewerPage`: `opened` and `fromStart` refs. When a finished, stopped or failed run's index first gives a `peak`, and the run did not open live, `jump(peak)` once and set `fromStart.current = true`. `togglePlay` starting play while `fromStart.current` resets the position to `{ t: 0, s: 0 }`; `seek` and `jump` from the reader clear `fromStart`. A live run still opens on its newest quarter-day and plays.

- [x] **Step 6: Panel heading**

`ResidentsPanel` list heading "What residents said"; close button label "Back to what residents said"; empty texts unchanged.

- [x] **Step 7: Run the checks**

Run: `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass. Browser at 1366 and 1440: map, timeline and side column all visible without page scroll.

- [x] **Step 8: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Lay out the Viewer as map and side column and open finished runs paused on their worst moment"
```

---

### Task 4: People on the map, click callouts, worst home

**Files:**
- Modify: `src/viewer/MapStage.tsx`, `src/lib/draw.ts`, `src/lib/words.ts`, `src/lib/upset.ts`, `src/pages/ViewerPage.tsx`, `src/viewer/ResidentsPanel.tsx`, `src/viewer/Popovers.tsx` (`MapKey`)
- Create: `src/viewer/useResident.ts`
- Test: `e2e/logic.spec.ts`, `e2e/tasks.spec.ts`

**Interfaces:**
- Consumes: `homeUpsetOf`, `quoteOf` (Task 2).
- Produces: `worstHome(agents: AgentState[], homes: Map<number, number>): number | null` (place id) in `lib/upset.ts`; `latestQuote(detail: ResidentDetail, now: number): string | null` in `lib/words.ts`; `useResident(runId: string, agentId: number | null, done: number): { detail: ResidentDetail | null; error: string | null }`; `callout(ctx: CanvasRenderingContext2D, anchor: [number, number], title: string, quote: string | null, bounds: { w: number; h: number }): void` in `lib/draw.ts`; `MapStage` props `worst: { placeId: number; label: string } | null` (replaces `WorstBlock`) and `callout: { agentId: number; quote: string | null } | null`; `ResidentsPanel` props `detail`, `detailError` (it no longer fetches).

- [x] **Step 1: Write the failing tests**

`e2e/logic.spec.ts`:

(`agents(burdens)` gives residents 0, 1, 2 … with those burdens; `detail` is a `ResidentDetail` with the three decisions in the comment.)

```ts
test('worstHome prefers homes where two or more live, by their average upset', () => {
  // home 10: residents 0 (0.6) and 1 (0.8); home 11: resident 2 (0.9)
  expect(worstHome(agents([0.6, 0.8, 0.9]), new Map([[0, 10], [1, 10], [2, 11]]))).toBe(10);
  expect(worstHome(agents([0.01, 0.01, 0.01]), new Map([[0, 10], [1, 10], [2, 11]]))).toBeNull();
});
test('latestQuote is the newest words at or before now', () => {
  // decisions at ticks 2 (utterance "a"), 5 (reflection "b"), 9 (utterance "c")
  expect(latestQuote(detail, 6)).toBe('b');
  expect(latestQuote(detail, 1)).toBeNull();
});
```

`e2e/tasks.spec.ts`, in "A resident can also be picked by clicking them on the map", after the click:

```ts
const picked = (await page.locator('.panel h2').innerText()).replace('Resident ', '');
await expect(page.locator('canvas.mapcanvas')).toHaveAttribute('data-callout', picked);
```

- [x] **Step 2: Run them to see them fail**

Run: `npx playwright test logic` → FAIL (`worstHome` not exported). `npm run e2e` → FAIL at `data-callout`.

- [x] **Step 3: People**

In `MapStage`: residents on a road are white dots (radius 0.3 ts, `--ink` stroke max(1.3, 0.07 ts)) with a filled `--ink` arrow (0.22 ts long) ahead of the dot in their heading: next position minus current, else current minus previous, else no arrow. No trails. Residents indoors are not drawn. Traffic-only residents are `--car` rounded rectangles 0.46 × 0.26 ts along their heading, no stroke, under the residents. Keep the keep-left offset and the selected resident's dashed route (now `--action`) and ring (`--action` with a white under-stroke). Night dim: `--ink` at 0.12 over the map rectangle. Hit testing: the nearest road dot within max(10, 0.7 ts); otherwise the tile under the pointer: a home → its most upset resident (from `homes` and `agents`), another building → the most upset resident inside it now, else nothing.

- [x] **Step 4: Callouts only on click**

Move the resident fetch from `ResidentsPanel` into `useResident`; `ViewerPage` calls it with `selected` and passes `detail`/`error` to the panel and `{ agentId: selected, quote: latestQuote(detail, pos.t) }` to `MapStage`. `callout` draws a white box (1 px `--action` border, 6 px corners, max 260 px wide, 8 px padding): "Resident {id}" in `600 12px Public Sans`, then the quote in `400 13px Literata`, upright, at most two lines ending in "…", or "No words yet at this moment." in `--ink-3`; a 1.5 px `--action` leader line from the box to the home's centre, with a 0.5 ts circle round the home. The box sits on the side of the home nearer the map centre, clamped inside `bounds`. `MapStage` sets `canvas.dataset.callout` to the agent id while a callout is drawn and deletes it otherwise. The old "Resident N" sign label goes.

- [x] **Step 5: Worst home instead of the worst block**

`worstHome`: group residents by home, prefer homes with two or more, highest mean burden, null below 0.05. At the peak tick `ViewerPage` passes `{ placeId, label }` with the label "Most upset: homes near the {kind}" (`nearestKind` measured from that home's building) or "Most upset: these homes"; `MapStage` draws a dashed `--ink` ring (radius 0.9 ts) round that building and `signLabel` above it (`signLabel` recoloured: `--bar` fill, white text). No `map.block` remains in `ViewerPage` or `MapStage`.

- [x] **Step 6: Map key**

`MapKey` "Residents" rows: white dot with arrow "On the move, pointing where they are going"; grey car "Traffic only: no AI, no mood"; "Click a home or a resident to read what they said".

- [x] **Step 7: Run the checks**

Run: `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass; `grep -n "block" frontend/src/viewer/MapStage.tsx frontend/src/pages/ViewerPage.tsx` → only the `fetchMapFor` grid fallback, if any. Browser: play a run; dots carry arrows, no trails, cars are grey, the map dims slightly at night.

- [x] **Step 8: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Draw residents as dots with arrows and traffic as grey cars, pin a quote on click and mark the worst home"
```

---

### Task 5: Resident panel tells their story first

**Files:**
- Modify: `src/viewer/ResidentsPanel.tsx`, `src/styles/viewer.css`
- Test: `e2e/tasks.spec.ts`

- [x] **Step 1: Write the failing test**

In step "9 and 10", replace `await page.getByText('About this resident').click();` with:

```ts
await expect(page.locator('.panel h3').first()).toHaveText(/How upset they were/);
await expect(page.locator('.traits')).toBeVisible();
await expect(page.locator('.uchart .mark').first()).toBeVisible();
```

- [x] **Step 2: Run it to see it fail**

Run: `npm run e2e` → FAIL (`.traits` hidden inside the closed `details`).

- [x] **Step 3: Story first**

Order: "How upset they were" chart over the 30 days (taller: 120 px), with a `circle.mark` (r 3.5, white stroke; `--ink` fill when the decision has `quoteOf` text, `--ink-3` otherwise) on the burden line at every decision; a mark is a button-like SVG element (`role="button"`, `tabIndex=0`, `aria-label` "{tick label}: “{first 60 chars of the quote}”" or "{tick label}: {decisionText}") that seeks to its tick; then "Reactions so far" (quotes in Literata), then "What they remember up to now", then "About this resident" as a visible `h3` with `dl.traits` (age, household, job, traits as stored). Remove the `details` wrapper.

- [x] **Step 4: Run the checks**

Run: `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass.

- [x] **Step 5: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Lead the resident panel with their upset over the run and put their profile underneath"
```

---

### Task 6: Compare with the verdict and chart first, then the towns

**Files:**
- Modify: `src/pages/ComparePage.tsx`, `src/compare/CompareChart.tsx`, `src/styles/compare.css`
- Test: `e2e/tasks.spec.ts`

**Interfaces:**
- Consumes: `useWorstMoment`, `MiniTown` (Task 2), `isOldTown` (Task 2), `RUN_SLOTS` (Task 1).

- [x] **Step 1: Write the failing test**

In step 11 add:

```ts
await expect(page.getByRole('region', { name: 'Verdict' })).toContainText(/by \d+\.\d points|about the same/);
await expect(page.locator('.towns .minitown canvas')).toHaveCount(2);
await fits1366(page);
```

- [x] **Step 2: Run it to see it fail**

Run: `npm run e2e` → FAIL at "by … points".

- [x] **Step 3: Verdict wording**

Two runs: "Overall, {worse} was worse by {d} points, averaging {hi} against {lo}." (d to one decimal), or the existing "about the same" sentence under the `TIE`. Three or four: "Overall, {worst} was the worst, averaging {hi}, {d} points above {calmest} at {lo}."

- [x] **Step 4: Order and towns**

Order inside `.main`: Verdict (`section.verdict`, ink on `--paper` with a 4 px `--action` left rule), the differ warning and the repeat note, the chart card, then `section.towns` "The towns at their worst moments": one card per picked run with its `LineKey`, label, a `MiniTown` at `summary.all.peak_tick` and "Worst: {tick label} · {peak} of 100", then the existing Side by side table. The picker on the left lists old-town runs with the "old town" tag. `CompareChart` colours read `RUN_SLOTS` tokens and `--ink`.

- [x] **Step 5: Run the checks**

Run: `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass. Browser at 1366: four picked runs fit two towns per row.

- [x] **Step 6: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Lead Compare with the verdict and chart and show each run's town at its worst moment"
```

---

### Task 7: New Run as a numbered checklist, town size picker removed

**Files:**
- Modify: `src/pages/NewRunPage.tsx`, `src/newrun/draft.ts`, `src/styles/newrun.css`
- Test: `e2e/logic.spec.ts`, `e2e/tasks.spec.ts`

**Interfaces:**
- Produces: `stepsDone(d: Draft, bad: Record<string, Problem>, noKey: boolean): [boolean, boolean, boolean]` in `draft.ts` (steps 1 to 3; step 4 is ticked by the page while the run starts).

- [x] **Step 1: Write the failing tests**

`e2e/logic.spec.ts`:

```ts
test('stepsDone ticks disruptions, who decides and town', () => {
  const d = blankDraft(2);
  expect(stepsDone(d, problems(d), false)).toEqual([false, true, true]);
  const placed = { ...d, disruptions: [{ key: 1, kind: 'roadblock' as const, severity: 0.8, start_tick: 8, duration: 40, tiles: [5], place_id: null }] };
  expect(stepsDone(placed, problems(placed), false)[0]).toBe(true);
  const ai = { ...d, who: 'ai' as const };
  expect(stepsDone(ai, problems(ai), true)[1]).toBe(false);
  const none = { ...d, agents: '0' };
  expect(stepsDone(none, problems(none), false)[2]).toBe(false);
});
```

`e2e/tasks.spec.ts`: in step 2 add `await expect(page.locator('ol.steps > li')).toHaveCount(4);` and `await expect(page.getByText('Map size')).toHaveCount(0);`; in step 3 after placing the roadblock add `await expect(page.locator('ol.steps > li').first()).toHaveAttribute('data-done', 'true');`; in step 4 add `await fits1366(page);` before `shot(page, 'new-run')`.

- [x] **Step 2: Run them to see them fail**

Run: `npx playwright test logic` → FAIL. `npm run e2e` → FAIL at `ol.steps`.

- [x] **Step 3: `stepsDone`**

Step 1: at least one disruption and no `dis-*` problem. Step 2: no `limit` problem, and not the AI with `noKey`. Step 3: no `agents`, `days` or `seed` problem.

- [x] **Step 4: Layout**

`.stage.newrun` grid: `aside.side` (the checklist, `var(--side-w)` wide) on the left, the map cell on the right with the tool row and `.hintsign` floating at its top. `EditorMap` insets: `{ top: tool row height + 28, right: 16, bottom: 16, left: 16 }`. `ol.steps` with four `li.step[data-done]`, each with a 22 px number badge (ink outline; done: filled `--action` with a white check) and its `h2`: 1 "Disruptions" (`h-dis`: refusal note, list, empty text), 2 "Who decides" (`h-who`: choice cards, model, limit), 3 "Town" (`h-town`: Residents, Length in days, Residents seed, then one line from the loaded map: "The same town for every run: {w} × {h} tiles, {homes} homes, {work} workplaces, {shops} shops, {parks} parks."), 4 "Run" (Name, Developer options, the general refusal note, summary, the filled Run button; ticked while `busy`). Field labels and ids stay as they are.

- [x] **Step 5: Remove the town size picker**

Delete the Map size field, the `town` confirm, `seedText` and its effect, `changeTown` and `applyTown`. Keep `mapSeed` and `size` in the draft for now so a reused grid run keeps its own town until Task 8.

- [x] **Step 6: Run the checks**

Run: `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass. Browser at 1366: the checklist scrolls inside its column; Run stays visible.

- [x] **Step 7: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Rebuild New Run as a numbered checklist beside the map and drop the town size picker"
```

---

## After the engine handoff (Tasks 8 to 13)

Start only once the engine session's first commit exists: layout data, `GET /api/map?layout=town2` (same shape, optional `block`, optional `streets` and place `name`), `map.layout` in run configs, regenerated `generated/types.ts`, and a free sample run on the new town.

### Task 8: New runs on the new town

**Files:**
- Modify: `src/api.ts`, `src/newrun/draft.ts`, `src/pages/NewRunPage.tsx`, `src/pages/RunsPage.tsx` (facts), `src/viewer/Popovers.tsx` (`RunDetails` facts), `src/pages/ComparePage.tsx` (`differences`)
- Test: `e2e/logic.spec.ts`, `e2e/tasks.spec.ts`

**Interfaces:**
- Consumes: `layoutOf`, `isOldTown`, `fetchMapFor` (Task 2).
- Produces: `CURRENT_LAYOUT = 'town2'`; `RunRequest = Required<Omit<GeneratedRunRequest, 'disruptions' | 'map_seed' | 'map_width' | 'map_height'>> & { disruptions: DisruptionRequest[] }`; `Draft` loses `mapSeed` and `size`, gains `dropped: number`; `MAP_SIZES` and `MapSize` are deleted.

- [x] **Step 1: Bring the engine commit onto this branch**

`git fetch` then merge the engine session's branch into this one (`git merge --no-ff <engine branch>`; the branch name is in this session's brief or `git branch -a`; ask the owner if it is unclear). If `frontend/src/generated/types.ts` conflicts, take either side and re-run `python scripts/gen_types.py`. Check: `python scripts/gen_types.py --check` exits 0 and `grep -n "streets" frontend/src/generated/types.ts` shows the field.

- [x] **Step 2: Write the failing tests**

`e2e/logic.spec.ts` (and flip the Task 2 assertion to `expect(isOldTown({})).toBe(true)`):

```ts
test('toRequest sends no map seed or size', () => {
  expect(Object.keys(toRequest(blankDraft(2))).filter((k) => k.startsWith('map_'))).toEqual([]);
});
test('reusing an old-town run drops its disruptions and says how many', () => {
  const old = draftFromRun(runWith({ map: { seed: 1, width: 31, height: 21 }, disruptions: [rb, cl] }), 2);
  expect(old.disruptions).toEqual([]);
  expect(old.dropped).toBe(2);
  const current = draftFromRun(runWith({ map: { layout: 'town2' }, disruptions: [rb, cl] }), 2);
  expect(current.disruptions).toHaveLength(2);
  expect(current.dropped).toBe(0);
});
```

(`runWith(config)` builds a `RunStatusResponse` with `decider: 'none'`; `rb`, `cl` are two `ConfigDisruption`s.)

`e2e/tasks.spec.ts`: `mapFor(request)` (no seed; update both callers) reads `${API}/map` (the current town), and `stretch(map, avoid)` replaces the row-10 shortcut: the first horizontal run of 4 road tiles (rows top to bottom, then x) that holds no tile of `avoid` or a 4-neighbour of one, and whose tiles plus `avoid` do not split the roads (`splitsNetwork` imported from `../src/lib/geometry`). Step 4 calls `stretch(map, [centreRoad(map), cornerRoad(map)])`.

- [x] **Step 3: Run them to see them fail**

Run: `npx playwright test logic` → FAIL. `npm run e2e` → FAIL until Step 4 lands.

- [x] **Step 4: Switch to the new town**

`CURRENT_LAYOUT = 'town2'`. `toRequest` stops sending `map_seed`, `map_width`, `map_height`. The traffic-only default is no longer hard-coded: a fresh draft takes `models.default_traffic` from `GET /api/models` (engine Task 3), and reusing an old-town run also resets `traffic` to it, since the old number was tuned for the old town. `draftFromRun` keeps every setting and, when `isOldTown(run.config)`, sets `disruptions: []` and `dropped` to how many there were. `NewRunPage` loads its map with `fetchMapFor({ map: { layout: CURRENT_LAYOUT } })`, and when `draft.dropped > 0` shows a `Note` in step 1: "This run was on the old town, so its {n} disruption(s) were left out. Place them again on this town." Runs and `RunDetails` facts drop "map N" for current-town runs; old-town runs read "old town, map N". `differences` compares `${layoutOf(c)}:${mapSeedOf(c)}:${w}x${h}` and says "different towns".

- [x] **Step 5: Run the checks**

Run: `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass (the walk-through now runs on the new town).

- [x] **Step 6: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Put every new run on the new town and drop an old-town run's disruptions on reuse"
```

---

### Task 9: Roads from road tiles: smooth strokes, junctions, roundabouts

**Files:**
- Create: `src/lib/roads.ts`
- Modify: `src/lib/town.ts` (`drawTown` roads), `src/styles/tokens.css` if needed
- Test: `e2e/logic.spec.ts`

**Interfaces:**
- Produces: `interface Chain { tiles: number[]; closed: boolean }`; `roadChains(map: CityMap): Chain[]` (the road graph split at tiles whose road degree is not 2; each chain lists tiles in path order including both end tiles, so a junction tile ends several chains; a loop of degree-2 tiles is one closed chain); `roundabouts(map: CityMap): { cx: number; cy: number; r: number }[]` in tile units (a 1 × 1 non-road island whose 8 neighbours are road → centre `x + 0.5, y + 0.5`, `r: 1`; a 2 × 2 island whose 12 neighbours are road → centre `x + 1, y + 1`, `r: 1.5`).

- [x] **Step 1: Write the failing tests**

```ts
test('roadChains splits a crossing into four arms', () => {
  const chains = roadChains(town(['..#..', '..#..', '#####', '..#..', '..#..']));
  expect(chains).toHaveLength(4);
  expect(chains.every((c) => c.tiles.length === 3 && c.tiles.includes(12) && !c.closed)).toBe(true);
});
test('roadChains keeps a staircase as one chain in path order', () => {
  const [c] = roadChains(town(['##...', '.##..', '..##.', '...##']));
  expect(c.tiles).toHaveLength(8);
  c.tiles.slice(1).forEach((t, i) => expect(Math.abs(t - c.tiles[i]) === 1 || Math.abs(t - c.tiles[i]) === 5).toBe(true));
});
test('roundabouts finds one- and two-tile islands', () => {
  expect(roundabouts(town(['.....', '.###.', '.#.#.', '.###.', '.....']))).toEqual([{ cx: 2.5, cy: 2.5, r: 1 }]);
  expect(roundabouts(town(['......', '.####.', '.#..#.', '.#..#.', '.####.', '......']))).toEqual([{ cx: 3, cy: 3, r: 1.5 }]);
});
test('the grid town is drawn from its road tiles alone', async ({ request }) => {
  const grid: CityMap = await (await request.get(`${API}/map?layout=grid&seed=1&width=31&height=21&block=10`)).json();
  const covered = new Set(roadChains(grid).flatMap((c) => c.tiles));
  expect(grid.tiles.every((t, i) => t !== TILE_ROAD || covered.has(i))).toBe(true);
  expect(roundabouts(grid)).toEqual([]);
});
```

- [x] **Step 2: Run them to see them fail**

Run: `npx playwright test logic` → FAIL (`roadChains` not found).

- [x] **Step 3: Implement `roads.ts`**

Walk from every node of degree ≠ 2 along each unused edge until the next such node; then collect left-over degree-2 cycles as closed chains. Visit nodes and neighbours in a fixed order (tile index; neighbours E, S, W, N) so chains come out the same every time.

- [x] **Step 4: Paint the roads**

In `drawTown`, replace the `block` loops with: for every chain, a path through the tile centres smoothed through midpoints (`moveTo(first)`, then for each inner vertex `quadraticCurveTo(vertex, midpoint(vertex, next))`, `lineTo(last)`; closed chains start and end at a midpoint), `lineCap` and `lineJoin` `round`. Two passes over all chains so junctions merge: edge `--hair` at 0.86 ts, then fill `--road` at 0.74 ts. Roundabouts: an extra `--road` ring stroke (radius `r`, width 0.74 ts) over the fill pass, then an island disc (radius `r − 0.45` tiles) in `--park` with one `--tree` canopy. Lane dashes on chains of 4 tiles or more: `--ink` at 0.22 alpha, width max(1, 0.05 ts), dash `[0.28 ts, 0.32 ts]`, along the same smoothed path, trimmed by 0.5 tile at ends that are junctions. No `map.block` anywhere in `town.ts`.

- [x] **Step 5: Run the checks**

Run: `npx playwright test logic` → PASS. `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass; `grep -n "block" frontend/src/lib/town.ts` → nothing. Browser: open the new-town sample run and an old grid run; roads are continuous, staircases read as diagonals, roundabouts are rings.

- [x] **Step 6: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Draw roads as smooth strokes along road tiles with merged junctions, roundabout rings and lane dashes"
```

---

### Task 10: Buildings in variants and filled block interiors

**Files:**
- Create: `src/lib/lots.ts`, `src/lib/buildings.ts`
- Modify: `src/lib/town.ts`, `src/viewer/Popovers.tsx` (`MapKey` buildings)
- Test: `e2e/logic.spec.ts`

**Interfaces:**
- Produces: `hash32(n: number): number` (any 32-bit integer mix, e.g. murmur3 `fmix32`); `variantOf(placeId: number, n: number): number` (`hash32(placeId) % n`); `lotsOf(map: CityMap): Int32Array` (per tile: the place id owning that building or empty tile, by a breadth-first spread over non-road tiles started from every building tile in place-id order, so ties go to the lower id; −1 for roads and unreached tiles); `terraceRuns(map: CityMap): number[][]` (maximal horizontal, then vertical, runs of three or more side-by-side home buildings, as place ids; a place is in at most one run); `drawPlace(ctx: CanvasRenderingContext2D, map: CityMap, v: View, place: Place, terrace: 'start' | 'mid' | 'end' | null): void` and `drawLots(ctx, map, v, lots: Int32Array, places: Map<number, Place>): void` in `buildings.ts`.

- [x] **Step 1: Write the failing tests**

```ts
test('lotsOf gives every empty tile to the nearest place, the lower id on a tie', () => {
  const m = town(['#####', '#B..#', '#...#', '#..B#', '#####']);
  const lots = lotsOf(m);
  expect([lots[7], lots[17], lots[12], lots[0]]).toEqual([0, 1, 0, -1]);
});
test('variantOf is stable and uses every variant', () => {
  expect(variantOf(7, 3)).toBe(variantOf(7, 3));
  expect(new Set(Array.from({ length: 50 }, (_, i) => variantOf(i, 3))).size).toBe(3);
});
test('terraceRuns finds three homes side by side and ignores pairs', () => {
  expect(terraceRuns(town(['#####', '#BBB#', '#####']))).toEqual([[0, 1, 2]]);
  expect(terraceRuns(town(['####', '#BB#', '####']))).toEqual([]);
});
```

- [x] **Step 2: Run them to see them fail**

Run: `npx playwright test logic` → FAIL.

- [x] **Step 3: Implement `lots.ts`**

As in the Interfaces block.

- [x] **Step 4: Paint lots and buildings**

`drawLots`: each owned non-building tile filled by its owner's kind (home `--garden`, work, shop and civic `--yard`, park `--park`), a `--hair` line where neighbouring tiles have different owners, and a `--tree` canopy (radius 0.28 ts, 0.85 alpha) on garden and park tiles where `hash32(tile) % 7 === 0`. `drawPlace` per kind, the front facing `entrances[0]`, footprint inset 0.1 ts:
- home: roof colour `[--roof-1, --roof-2, --roof-3][hash32(id) % 3]`; variant `variantOf(id, 2)`: 0 detached (hipped roof, four faces shaded 0.92 / 1 / 1.08 / 0.96 of the roof colour), 1 semi-detached (gable along the front with a party line across the middle); a terrace piece draws one continuous gable strip across the run with party lines at tile edges. Touches by `hash32(id)` bits: chimney (bit 2, `--ink` 0.12 ts square), solar panels (bit 3, `--ink` at 0.55 with hairline grid, on the back face), a car in the drive (bit 4, `--car` on a neighbouring lot tile of the same place), and always a garden path (`--yard`, 0.12 ts) from the door to the entrance road.
- work: flat roof `--flat-1` with a parapet hairline; variant 0 two rooftop units, variant 1 a glazed stripe (`--paper` at 0.6).
- shop: flat roof `--flat-2` with a `--roof-1` awning band (0.16 ts) on the front.
- civic: hipped roof `--roof-2` over the full tile, `--yard` forecourt on its front lot tile, a flagpole dot.
- park: no building; `--park` tile, two to four canopies, a curved `--yard` path.

Touches, chimneys and paths are skipped when `ts < 12`. `drawTown` order: ground, lots, roads, buildings. `MapKey` "Buildings" shows one swatch per kind from these colours.

- [x] **Step 5: Run the checks**

Run: `npx playwright test logic` → PASS; `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass. Browser: no bare ground inside blocks on the new town; the grid town also gets gardens and yards.

- [x] **Step 6: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Draw buildings with roofs in several variants and fill block interiors with gardens and yards"
```

---

### Task 11: Upset on the map: home glow and street heat

**Files:**
- Modify: `src/lib/upset.ts`, `src/lib/town.ts`, `src/lib/peek.ts`, `src/ui/MiniTown.tsx`, `src/viewer/MapStage.tsx`, `src/viewer/Popovers.tsx` (`MapKey`), `src/pages/ViewerPage.tsx` (stats ramp)
- Test: `e2e/logic.spec.ts`

**Interfaces:**
- Consumes: `upsetStep`, `stepColour` (Task 1), `homeUpsetOf`, `WorstMoment` (Task 2), `roadChains` neighbours (Task 9).
- Produces: `streetHeat(frame: Frame | null, residents: number): Map<number, number>` (road tile → steps lost there this quarter-day, counting columns `0..residents − 1` only, one per pair of consecutive steps on the same road tile); `heatStep(count: number): 0 | 1 | 2 | 3 | 4` (`0 → 0`, `1–2 → 1`, `3–5 → 2`, `6–11 → 3`, `12+ → 4`); `heatTick(tick: number): number` (the evening before a night tick, else the tick itself); `TownOpts` gains `heat?: Map<number, number>`; `WorstMoment` gains `frame: Frame | null` (the frame at `heatTick(tick)`).

- [x] **Step 1: Write the failing tests**

```ts
test('streetHeat counts residents who stay on the same road tile', () => {
  const frame = { tick: 1, steps: [[5, 7, -3], [5, 8, -3], [6, 8, -3]] };
  expect([...streetHeat(frame, 1)]).toEqual([[5, 1]]);
  expect([...streetHeat(frame, 2)].sort()).toEqual([[5, 1], [8, 1]]);
  expect(streetHeat(null, 40).size).toBe(0);
});
test('heatStep bins steps lost', () => {
  expect([0, 1, 2, 3, 5, 6, 11, 12, 40].map(heatStep)).toEqual([0, 1, 1, 2, 2, 3, 3, 4, 4]);
});
test('heatTick uses the evening before a night', () => {
  expect([heatTick(3), heatTick(5), heatTick(0)]).toEqual([2, 5, 0]);
});
```

- [x] **Step 2: Run them to see them fail**

Run: `npx playwright test logic` → FAIL.

- [x] **Step 3: Implement the counts**

As in the Interfaces block. Traffic-only columns (index ≥ `residents`) are left out: heat shows time lost by the residents whose upset the run measures.

- [x] **Step 4: Paint them**

Home glow replaces the home fill: for `upsetStep(u) ≥ 1`, a ring round the building footprint (outset 0.06 ts, width max(2, 0.12 ts), `stepColour(step)`, `shadowBlur` 0.35 ts in the same colour). Street heat: for each tile with `heatStep ≥ 1`, strokes from its centre to the midpoint towards each road neighbour, width 0.5 ts, `stepColour(step)` at 0.85 alpha, round caps, drawn after the road fill and before lane dashes. `MapStage` passes `heat: streetHeat(frame, agents.length)` for the watched quarter-day (nothing at night). `useWorstMoment` also loads the frame at `heatTick(peak)`; `MiniTown` passes `homeUpset` and `heat`. Disruption areas (`drawAreas`) change from yellow and orange fills to `--ink` hatching (45°, 1 px lines 4 px apart, 0.25 alpha) so warm colours on the ground mean upset only. `MapKey` and the stats ramp: "Home ring: the most upset person living there" with swatches "2–3, 4–5, 6–7, 8–10 of 10"; "Street colour: time residents lost there this quarter-day" with "1–2, 3–5, 6–11, 12+ steps".

- [x] **Step 5: Run the checks**

Run: `npx playwright test logic` → PASS; `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass. Browser: during a closure, streets near it heat up and homes ring; Runs and Compare mini towns show the same at the worst moment.

- [x] **Step 6: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Ring homes by their most upset resident and heat streets by the time residents lose there"
```

---

### Task 12: Street and place names

**Files:**
- Create: `src/lib/names.ts`
- Modify: `src/api.ts` (`placeLabel`), `src/lib/town.ts` (`drawNames`), `src/viewer/MapStage.tsx`, `src/newrun/EditorMap.tsx`, `src/viewer/DisruptionList.tsx`, `src/newrun/DisruptionItem.tsx`, `src/viewer/Popovers.tsx` (`RunDetails` list)
- Test: `e2e/logic.spec.ts`

**Interfaces:**
- Consumes: `CityMap.streets?: { name: string; tiles: number[] }[]`, `MapPlace.name?: string | null` (engine types).
- Produces: `streetAt(map: CityMap, tile: number): string | null` (the first street listing the tile); `placeName(map: CityMap, placeId: number): string | null`; `disruptionTitle(map: CityMap, d: ConfigDisruption): string` (closure on a named street: "{street} closed"; roadblock: "Roadblock on {street}"; construction at a named place: "Construction at {name}"; otherwise `KIND_LABELS[kind]`; a closure or roadblock is named by its middle tile); `drawNames(ctx: CanvasRenderingContext2D, map: CityMap, v: View): void` in `town.ts`.

- [x] **Step 1: Write the failing tests**

```ts
test('disruptionTitle names the street or place, and falls back to the kind', () => {
  const m = { ...town(['#####', '.B...']), streets: [{ name: 'Elm Road', tiles: [0, 1, 2, 3, 4] }] };
  m.places[0].name = 'Mill Lane School';
  expect(disruptionTitle(m, { kind: 'road_closure', severity: 1, start_tick: 0, duration: 4, tiles: [1, 2, 3] })).toBe('Elm Road closed');
  expect(disruptionTitle(m, { kind: 'construction', severity: 1, start_tick: 0, duration: 4, place_id: 0 })).toBe('Construction at Mill Lane School');
  expect(disruptionTitle(town(['###']), { kind: 'roadblock', severity: 1, start_tick: 0, duration: 4, tiles: [1] })).toBe('Roadblock');
});
```

- [x] **Step 2: Run it to see it fail**

Run: `npx playwright test logic` → FAIL.

- [x] **Step 3: Implement**

`names.ts` as in the Interfaces block. `placeLabel` returns `placeName` when there is one, so `plainRefs` reads "goes to Riverside Park". `drawNames`: each street once, on its longest straight horizontal (preferred) or vertical stretch of 4 tiles or more, centred, text `600 {clamp(10, 0.6 ts, 13)}px Public Sans` in `--ink` at 0.75 with a 3 px `--road` halo, vertical names rotated −90°; skipped when `ts < 13` or the text is longer than the stretch. Named places: `500 11px` under the building with a `--ground` halo. Called by `MapStage` (before residents) and `EditorMap`; `MiniTown` gets none (its tiles are below 13 px). `DisruptionList`, `DisruptionItem` titles and the `RunDetails` list use `disruptionTitle`. The grid town has no names, so it reads as before.

- [x] **Step 4: Run the checks**

Run: `npx playwright test logic` → PASS; `npx tsc -b --noEmit`, `npm run build`, `npm run e2e` → all pass. Browser: names sit on roads without overlapping signs; disruptions read "Elm Road closed".

- [x] **Step 5: Commit on this session's branch**

```bash
git add frontend/src frontend/e2e
git commit -m "Name streets and places on the map and describe disruptions by them"
```

---

### Task 13: Final check across both towns

**Files:**
- Modify: whatever the checks below turn up; `docs/screens/*.png` (rewritten by the walk-through)

- [x] **Step 1: Full automated pass**

Run: `npx tsc -b --noEmit` → no output. `npm run build` → "built in". `npm run e2e` → every test passed, `docs/screens` rewritten.

- [x] **Step 2: Old runs on the real database (no runs started)**

Start the backend on `data/sandbox.db` and `npm run dev`. On Runs, turn on "Show older runs": every old run shows "old town". Open a 31 × 21 grid run, a 41 × 31 "Large" grid run and a run recorded before 6 Nov (no `block`): each draws with smooth roads, gardens and buildings, replays, opens paused on its worst moment, and compares with another old run.

- [x] **Step 3: Browser check at 1366 × 768 and 1440 × 900**

All four screens: no horizontal scroll, one filled button per view, Public Sans and upright Literata only, nothing slanted, short quiet transitions, none with the OS reduced-motion setting on, the network panel shows no request outside localhost.

- [x] **Step 4: Commit on this session's branch**

```bash
git add frontend docs/screens
git commit -m "Refresh the screens and fix what the final check across both towns found"
```
