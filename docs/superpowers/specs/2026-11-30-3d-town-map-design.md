# 3D town map: design

Date: 30 Nov 2026. Repo: `C:\Users\joshu\Desktop\2026Repos\FYPFinalSubmission`, frontend only.
Status: draft for the user's approval. Moves into the repo as `docs/superpowers/specs/2026-11-30-3d-town-map-design.md` on the build branch.

## Why

The map is the centre of the demo and the user thinks it looks bad. They want a town that looks like a professional architect's model, built like a city builder (pick a tool, place roads and buildings), and watched in 3D. It must look grown-up: no cartoon kits (Kenney was rejected) and not a SimCity copy.

## What stays the same (hard rules)

- **The simulation, backend and AI do not change.** The town is still the 2D tile grid (`CityMap`: tiles EMPTY/ROAD/BUILDING, places home/work/shop/civic/park). The AI and movement tracking still see only the grid. 3D is just how the frontend draws it.
- **Map edits still go through `RunConfig.map.edits` and `/api/map/preview`**, and the backend (`edit_map` in `src/sandbox/domain/citymap.py`) is still the only judge of whether a town is valid. Preset street plans (`LAYOUTS`) stay as they are.
- **Every current map feature keeps working** (full list below). Only the look changes, plus the placing method the user chose (1B).
- **Colour meanings stay** (`frontend/src/styles/tokens.css`):
  - street heat is blue `--heat`;
  - upset runs from `--u1` to `--u4`;
  - where a placement or disruption reaches is magenta `--reach`;
  - signs use `--orange`, `--yellow` and `--red`;
  - the selected route and ring use `--map-action`;
  - ink is `--map-ink`.
- React stays on 18. No new dependency except `three`.

## Non-goals

- No backend, schema or sim change.
- No multi-tile buildings. Each building is still exactly one tile.
- No phone layout: laptop and projector only.
- No sound, day/night lighting show or weather.

## Anti-goals (a failure even if it works)

- It looks childish or toy-like, or like a game asset pack.
- Labels collide or become unreadable at some angle.
- A demo stalls: the frame rate drops on a laptop, or the map goes blank while a run plays.

## Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| **A** | **Plain three.js (0.187) behind a small shared scene module** | One dependency. Imperative like today's `town.ts`. The approved mockups are already built this way. | **Picked by the user** |
| B | react-three-fiber v8 + drei v9 on React 18 | Declarative, but 2–3 extra dependencies on an older version line, and a second style of code. | Rejected |
| C | React 19 + react-three-fiber v9.8 | The newest tools, but a React upgrade touching every screen, for a look-only change. | Rejected |

## The look (approved: look A, "architect's model", green-tinted ground)

The palette is from the approved mockup. Put it in one exported constant and read it from CSS tokens where a token exists.

```
bg #EEF1EC   ground #DAE4D2   lot #F1F3F0   road #CDD2D3   lane dash #F7F8F6
park #C9DCBD tree #A6C59B     trunk #B5AC9F
walls  home #F7F5F1 work #F0F3F6 shop #F6F2EB civic #F2F5F9
roofs  home #DCD6CD work #E1E6EC shop #E6DFD4 civic #CBD6E5
office floor bands #D5DCE4  shop awning #C9D1D9  civic dome #CFD9E6
```

Buildings are drawn by code. There are no model files. Each building takes its size and height from a hash of its tile, so the same town always looks the same:

| Place | Shape |
|---|---|
| Home | A box with a hip roof. |
| Workplace | A 3–8 floor block with floor bands, a roof slab and a plant box. |
| Shop | A low box with a roof slab and an awning on the side facing the road. |
| Civic | A podium, a box and a dome. |
| Park | A green pad with 2–3 low-poly trees. |

Empty lots next to roads sometimes get a tree. Roads are flat slabs, with centre dashes on straight runs.

Lighting:

- one hemisphere light and one soft-shadow sun;
- an orthographic camera at an isometric-style angle;
- matte materials (roughness about 0.9, no metalness).

The mockup reference is in `mockups/`, next to this doc. It holds `parts.template.html` and `labels.template.html` (the sources), `parts-v2.html` and `labels.html` (rendered with the real town2), and `town2.json`. These files are copied into the repo alongside the spec at `docs/superpowers/specs/2026-11-30-3d-town-map-mockups/`. The geometry recipes in `building()` there are the starting point.

## Parts chosen by the user

| # | Part | Choice |
|---|---|---|
| 1 | Placing | **1B: toolbar and brush.** Pick a tool; a see-through ghost follows the pointer, with a magenta square where it's allowed and a grey dashed square plus the reason where it isn't. Click to place; drag to paint. Esc or the select tool puts it down. |
| 2 | Camera | **2A: free rotate.** With no tool held: left-drag rotates, right-drag pans, the wheel zooms. In the builder with a tool held, left-drag paints (1B), right-drag rotates and middle-drag pans (my call). Polar angle is clamped (about 0.15–1.3 rad) so the camera can't go under the ground. |
| 3 | Upset | **3A: coloured house.** A home's walls take its upset step colour (`--u1`…`--u4`) and the roof a slightly darker shade. Homes with no one upset stay pale. |
| 4 | Labels | **4C: callouts at the edges.** Labels sit in tidy columns down the left and right sides of the map, each with a thin leader line and a dot to its spot. Left or right side is chosen by which half of the screen the spot is in. Within a side, labels are sorted by height and spaced so they never overlap. Re-laid every frame, so rotating keeps them tidy. Line colour follows meaning: red for signs, `--u4` for upset, ink otherwise. |
| 5 | Pointing | **5A: lift.** The hovered or opened building rises (about 0.28 tiles, eased) and its shadow stretches. A card names it. |

Small maps (Runs preview, Compare) and the Report map: a **still picture** of the same 3D town at the default angle, not a live scene.

## Feature parity: screen by screen

### New Run builder (`newrun/EditorMap.tsx`, driven by `pages/NewRunPage.tsx`)

What the map does today, and what it does in 3D:

- **Disruption tools** (`roadblock`, `road_closure`, `construction`):
  - Today they work through `placing`, `why(tile)`, `preview(tile)` and `onAct(tile)`.
  - In 3D the same props drive a magenta square (allowed) or a grey dashed square (refused) under the pointer, and the refusal reason shows as a tooltip.
  - A road closure's first tile (`pending`) and its line (`preview().tiles`) show as magenta (ok) or grey (not ok) squares.
  - Placed disruptions show as 3D sign objects (below), numbered when `numbered` is set.
- **Map editing**:
  - Today: the "Edit map" tool, then click a tile to lift it, then a picker of 7 kinds.
  - New: when "Edit map" is the active tool, a second tool row shows the seven build tools: Home, Shop, Work, Civic, Park, Road and Empty, each with its colour swatch.
  - With no build tool held, a click still lifts the tile and opens today's picker. This is the same path the keyboard uses.
- **Brush strokes**:
  - Clicking places one tile. Dragging builds a stroke: every tile the pointer crosses while the button is held, skipping tiles the client pre-check refuses.
  - The stroke shows as ghosts while dragging.
  - On release, the page calls `applyEdits([...edits, ...strokeEdits])` once. That is one backend call per stroke, not per tile.
  - If the backend refuses, the stroke is dropped, the map stays as it was, and the reason shows in the existing refusal line. Today's behaviour is unchanged here.
  - `MAX_EDITS` (200) still applies. A stroke that would go over it is refused with the existing message.
- **Client pre-check for the brush** (for the ghost colour only):
  - It mirrors the backend's rules, read from `edit_map`: a new road must touch a road, and a building needs a road beside it.
  - The backend checks these once, after all of a request's edits are applied. So the pre-check treats tiles already in the current stroke as done: a road painted outward from the network passes tile by tile.
  - Turning a road to Empty can leave a building with no road beside it. The backend then refuses the whole stroke.
  - A tile holding a placed disruption is refused with the existing "Move or remove it first" message.
  - It must not add rules the backend doesn't have. The mockup's "Set this road to Empty first" was invented and is dropped.
  - Rules that need the whole town (the network stays in one piece; at least one home, work, shop and civic remain) are left to the backend.
- **Painting a tile that already has an edit** replaces that tile's earlier edit instead of adding a new one, so repainting doesn't eat into the 200-edit cap. Order among the remaining edits is kept (my call).
- **Undo** puts back the edit list as it was before the last stroke. The page keeps a stack of earlier edit lists, one per stroke, which also covers replaced edits. Reset is unchanged and clears the stack.
- **Keyboard**:
  - Today's keyboard cursor stays: `onCursor`, `label` and `describedBy`. Arrow keys move a cursor square in grid directions (not screen directions) whatever the camera angle (my call).
  - Enter or Space acts with the current tool.
  - With "Edit map" active and no build tool picked, Enter opens today's 7-choice picker beside the cursor square. That is the keyboard path, and it keeps the existing picker markup (`aria-label="Change this tile to"`, `aria-pressed` buttons).
- **Preset towns**: the street plan picker and the random building mix are unchanged. The scene rebuilds when `map` changes.

### Run Viewer (`viewer/MapStage.tsx`)

Everything it draws today, in 3D:

- **Street heat:**
  - `streetHeat(frame, residents)`, stepped by `heatStep`, drawn as a blue `--heat` overlay on road tiles.
  - The overlay is stronger for higher steps.
  - Nothing at night, as today.
- **Home upset:** `homeUpsetOf` and `upsetStep` set each home's colour (3A).
- **Hover or opened building:** it lifts (5A). Clicking a building opens today's place card (the `placecard` dialog, the same markup, focus and Esc handling). The card is positioned beside the building's projected screen point instead of its grid square.
- **Disruption areas** (`drawAreas`): magenta `--reach` translucent squares on the affected tiles while the disruption is active.
- **Signs** (`drawSigns`):
  - Each disruption gets a small 3D object at its spot: a red and white barrier with cones for a roadblock or closure, and a fenced pad with cones for construction.
  - Sign state (`soon`, `on`, `ended`, from `stateOf`) is shown by fading or greying, the same as today.
  - The sign's title and number go in a 4C callout.
- **Residents on roads:**
  - Each is a small upright ink figure on a white base, with a short ink arrow on the ground showing their heading.
  - They keep left (Malaysia), offset by 0.2 tiles as today.
  - They slide between tiles using the fractional `step`, as today.
  - People indoors are not drawn.
- **Traffic-only residents:** small grey `--car` blocks, rotated to their heading.
- **Selected resident:** their route this quarter-day is a dashed `--map-action` line on the ground, plus a `--map-action` ring (with a white outer ring) around them while they're out.
- **Most upset home (`worst`):** a dashed ink ring on its lot, and its label as a 4C callout.
- **Pinned quote (`callout`):**
  - It shows as a 4C callout box holding `Resident N · time` and the quote, with its leader line to the resident's home and a `--map-action` ring on that home.
  - As today, when the quote shows, the worst home keeps its ring but loses its label.
- **Street names** (`drawNames`), decided by the user: only streets with a disruption on them get a name callout, plus the street under the pointer (found with `streetNear`) while the pointer is on a road. The other streets are not named.
- **Night:** dim the scene by the same amount as today's 12% ink wash (lower the light intensity or add a full-screen ink overlay).
- **Picking (`pickAt`):**
  - The nearest resident on a road within 0.7 tiles on screen wins. Otherwise, the building under the pointer (raycast) is picked.
  - A click only counts if the pointer moved under 4 px; a bigger move is a camera drag.
  - The tooltip text is unchanged (`Resident N`, `upset X of 10 · on the move`).
- **`insets`:** the default camera frames the town inside the insets, as `fitView` does today.

### Small maps: Runs preview (`runs/RunPreview.tsx`) and Compare (`pages/ComparePage.tsx`), both through `ui/MiniTown.tsx`

- `MiniTown` keeps its props (`moment`, `disruptions`, `label`, `tick`) and its `<canvas role="img" aria-label data-tick>`.
- It asks the shared scene to render the town at the default angle: upset colours, heat and signs for that moment, and no residents (as today).
- It copies the result into its own 2D canvas with `drawImage`. One hidden WebGL renderer serves every small map. This avoids the browser's limit on live WebGL contexts and keeps the Report printable.

### Report map (`pages/ReportPage.tsx`, its own `StreetMap`)

- Today it draws the town, the six most-hit streets in upset colours, numbered circles that match the table, and the signs. It renders at 2× so it prints sharply.
- New (my call; the user asked for every screen to get the new look):
  - The same still render at the default angle, rendered at 2× device pixels for print.
  - The six streets are coloured on their road tiles with the same upset colours.
  - The numbers are dots projected onto each street's middle tile, in the same style and numbering as today, so the table still matches.
  - Signs are drawn as the 3D sign objects.
- The 2D drawing code is then unused, and is removed.

## Test hooks (my call)

- **`canvas.mapcanvas`** stays on the Viewer and builder map canvas.
- **`data-callout`** keeps its meaning.
- **`data-grid`** is replaced. A rotating view can hide a building's ground centre behind a taller one, so a fixed ground-to-screen mapping can't click buildings reliably. Instead:
  - the map canvas gets a `townPoint(tile)` function, which returns a visible screen point that picks back to that tile;
  - the canvas gets `data-ready="1"` once a map is drawn;
  - `clickTile` in `e2e/tasks.spec.ts` calls `townPoint`.
- **`data-tick`** on small-map canvases is unchanged.

## Code shape (my call; details left to the builder)

- **`frontend/src/lib/town3d/`**: the scene module.
  - It builds the town from a `CityMap` using instanced meshes per part type. The map is 41×31, about 1,300 tiles.
  - It exposes `setOverlays(...)` (heat, upset, areas, signs, route, rings, ghosts), `setMovers(...)`, `project(tile or world point)`, `pick(clientX, clientY)`, `renderStill(...)` and `dispose()`.
  - It owns the camera and controls (`OrbitControls`).
- **`frontend/src/lib/callouts.ts`**: the 4C layout. It is pure, testable code: given anchor points and label sizes, it returns label positions and leader lines.
- `MapStage`, `EditorMap` and `MiniTown` keep their prop interfaces and switch their drawing to the scene module. The 2D-only helpers in `town.ts`, `buildings.ts` and `draw.ts` are removed once nothing uses them.
- **Work goes on a new branch, `map-3d`, started from `main`** (decided by the user). `blueprint-redesign`, the overall redesign, is still identical to `main` apart from an unsaved font swap. It is left alone, and the two branches are merged when both are done. The callout labels use the font token, not a fixed font name, so the font swap carries over.

## Left to the builder

Exact geometry sizes, instancing details, the shadow-map size, the easing curves, the sign object details within the colour rules, the code layout inside `town3d/`, and the frame-rate budget. The target is a smooth frame rate on the user's laptop with every resident moving.

## Also affected

The Final Report's 4.5 screenshots (`D:\FYProject\07-Documentation\fr-figures-ch4\4.5.*.png`) show the old map and will need retaking after this lands.
