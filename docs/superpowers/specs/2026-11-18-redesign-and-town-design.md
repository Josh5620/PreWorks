# Redesign and the bigger irregular town: design

Date: 2026-11-18. Status: draft for the owner's approval. Nothing is built until the owner says go.

## Intent

The owner finds the product "simple and ugly": a town of grey squares on a plain grid, residents as dots with grey trails, and four plain screens. The app is judged by examiners (live demo, a 3 to 5 minute video, one screenshot per screen in the Final Report, due 16 Dec 2026) and by 5 or 6 UAT testers working through 8 tasks. It has to look like a credible professional tool and make one thing obvious: **where people are getting annoyed trying to get to the places they need to go, and why, in their own words.**

Two pieces of work, built at the same time in two sessions:

1. **Redesign (frontend only):** a new look for Runs, New Run, Viewer and Compare, and a new map drawing.
2. **Bigger irregular town (engine):** replace the 31 × 21 grid town with a bigger town of irregular streets.

Product truth lives in `PRODUCT.md` (local, git-ignored); the visual direction contract lives in `.impeccable/surfaces/frontend-src-pages-viewerpage-tsx.md` (local). This document is the shared spec for both sessions.

## Goals

- A judge understands within a minute what the app does and sees upset on the map at a glance.
- The town reads as a real place: real roads and junctions, buildings with roofs and variety, no empty block interiors.
- Every screen looks like a polished professional tool in one consistent system.
- The new town keeps jams forming, so disruptions still matter.
- All results the report uses are redone on the new town and still reproducible.

## Non-goals

- No change to what the screens do or the order of steps (owner: "look only"); the 8 UAT tasks keep working, with wording updates only.
- No change to the AI prompt, decisions, memory or the burden rules beyond what the town itself changes.
- No new product name: it stays **Agent sandbox** (owner, 2026-11-17).
- No country-specific visuals (owner chose a generic town).

## Anti-goals (would make it a failure even if it works)

- Looks like a game, cartoonish or toy-like (owner).
- Too busy to follow (owner).
- Italic or cursive type anywhere (owner).
- Fussy building trivia getting in the way of the point: upset on the map (owner).
- Old runs that stop opening, replaying or comparing.

## Decisions the owner made (2026-11-17 / 18)

| Part | Decision |
|---|---|
| Visual direction | **Masterplan Board**: the town drawn as an architect's illustrated site plan (chosen on the decision page over the rolled "Public Consultation" and the category standard) |
| Fonts | **Public Sans** for the interface; **Literata, upright** for residents' own words. No italics anywhere |
| Colours | **Planning green**: dark green top bar `#1E2B24`, map ground `#EEF1EC`, hairlines `#D7DED8`, ink `#1E2B24`, action green `#2E6B4F`, light action on the dark bar `#7FB89A`, parks `#C7DDBF`, trees `#4E7F57`, roofs varying `#B5643F` / `#6B7461` / `#9B7B5C`. Upset scale, calm to very upset: `#F6E7B8`, `#EDB35C`, `#D6652E`, `#A6261C` |
| Buildings | Medium detail: real roofs plus a few touches (chimneys, solar panels, a car in a drive, garden paths). Homes are a mix of detached, terrace rows and semi-detached. Shops, offices and public buildings are the builder's call (owner: "doesn't matter") |
| Upset on the map | **Homes glow** by their most upset resident (a coloured ring around the house) **and streets heat up** amber to red by how much time people lose there |
| People | Neutral dots with a small direction arrow, **no trails**; traffic-only residents as small grey cars |
| Runs page (first screen) | **List + preview**: runs listed on the left; the picked run previews on the right with its town, index line and the most upset quote, plus an Open button |
| Viewer | **Map + side column**: large town left with playback and the index chart under it; disruptions and "What residents said" in a column on the right |
| Compare | **Verdict and chart first**: which run was worse and by how much, the index lines overlaid, then the towns side by side |
| New Run | **Numbered checklist**: steps 1 Disruptions, 2 Who decides, 3 Town, 4 Run on the left, ticking off as done; map editor on the right |
| Town | **Bigger and irregular** (about 41 × 31 tiles): curved and uneven streets, roundabouts, T-junctions, a cul-de-sac, blocks of different sizes |
| Old runs | Hidden behind a **"Show older runs"** toggle on the Runs page, labelled "old town" when shown |
| Town size picker | **Removed** (owner, 2026-11-18): one fixed town for every new run; New Run's step 3 shows the town with nothing to pick |
| Map callouts | **Only on click**: clicking a home pins its resident's latest quote on the map with a leader line to the home; no callouts otherwise |
| Names | **Streets and key places are named** with invented names (for example Elm Road, Mill Lane, Riverside Park); disruptions are described by them ("Elm Road closed") |
| Resident panel | **Their story leads**: upset over the 30 days with reactions and quotes along it; profile (age, household, job, traits) underneath |
| Night | **Slight dim** of the map at night ticks |
| Main number | Keeps the name **Disruption index**, with a one-line explanation under it |
| Opening a finished run | The Viewer **opens paused on the worst moment**; play starts from day 1 |
| Motion | **Subtle**: short, quiet transitions; the moving residents are the main motion; respects reduced-motion settings |
| Process | Both pieces at once in two sessions, each on its own branch, committing there; merge into `main` and push only with the owner's OK |

## Approaches considered

1. **Both at once in two sessions (chosen).** The engine works on a tile grid; "curved" streets are laid out on that grid and drawn smoothly on screen, so the redesign and the town touch different files and the screens pick up the new town through the existing map API. One paid re-run round at the end, on the finished product.
2. **Town first, then the redesign.** Safest order, but nothing visible changes until the engine work is done.
3. **Redesign first, then the town.** New screens soonest, but the map art is tuned twice.

## Constraints

- Stack stays as built: Python 3.11 package `sandbox`, FastAPI, React + Vite + TypeScript, canvas map (`frontend/src/viewer/MapStage.tsx`), SQLite.
- **Reproducibility (NFR-01):** every stored run must still rebuild its own town from its config and replay exactly. Runs recorded on the grid town keep the grid town.
- Judged at laptop width, 1366 px and up; the demo should not depend on the internet (fonts served locally).
- Paid AI runs need the owner's go each time, with a cost estimate first.
- The report must never say the town change affects any result (owner's rule); the E2 pre-registration gets an addendum before any paid run on the new town, as on 11 Nov.

## The shared contract between the two sessions

- **Map layouts are versioned.** A run's config records `map.layout`: `"grid"` (every run so far; absent means grid) or a new value for the irregular town (suggested `"town2"`). `generate_map` (or a sibling) builds the right one; the grid generator is untouched.
- **`GET /api/map` gains a `layout` query parameter** (default: the current layout). The response shape (`width`, `height`, `tiles`, `places`) stays the same; `block` becomes optional, because the irregular town has no fixed block size.
- **The frontend never relies on `block`** for drawing. Anything that uses it today (for example the "most upset block" outline in `MapStage.tsx`) is replaced by something layout-independent.
- **`/api/runs` and the run config expose the layout,** so the Runs page can tell old-town runs from new ones.
- **Names are display data.** The new layout carries street and place names; `GET /api/map` returns them as an optional field (for example `streets`: name plus its road tiles, and a `name` on named places). The grid town returns none. Names never enter the AI prompt, so they cannot change any result.

## Piece 1: the redesign (frontend session)

Scope: `frontend/src/` only (pages, `viewer/`, `newrun/`, `compare/`, `ui/`, `styles/`), plus the one map API parameter above if the engine session has not added it yet (coordinate; do not both write it).

- **System:** Planning green tokens and Public Sans / Literata, served from the project (for example `@fontsource` packages), one spacing rhythm, 1 px hairlines, 6 px corners, one filled action button per view.
- **Map renderer:** roads drawn as continuous smooth strokes along road-tile centrelines, with proper junction joins, roundabout rings and lane dashes; buildings drawn top-down per place kind in several variants, the variant picked deterministically from `place_id`. Block interiors that hold no place are filled with drawn gardens, yards and back lots belonging to the neighbouring buildings (drawing only, no engine meaning), so there is no empty space.
- **Upset:** the home ring in the upset scale for the most upset resident living there (exists today as `homeUpset`); street heat per road tile from the time people lose there, computed from the frames already fetched (a resident who stays on the same road tile from one step to the next while travelling is losing time). Show only what the run worked out.
- **People:** neutral dots with a direction arrow, trails removed; traffic-only residents as small grey cars.
- **Screens:** the four layouts in the table above. The Viewer keeps every current feature (playback, jump to disruptions and worst moment, decisions panel, resident detail, live follow, stop); the Runs page keeps rename, reuse, compare picks; New Run keeps every setting and check; Compare keeps the differ warning.
- **Runs page toggle:** "Show older runs" (off by default) reveals runs whose layout is not the current one, each labelled "old town".
- **Done when:** all four screens are rebuilt in the system, old and new runs both open, `npm run build` and the browser walk-through pass, and the screens are checked at 1366 and 1440 px.

## Piece 2: the bigger irregular town (engine session)

Scope: `src/sandbox/domain/citymap.py` (and a layout data file if hand-authored), the run config and API plumbing for `map.layout`, traffic tuning, scenario placements and the E2 addendum. No paid runs.

- **Layout:** about 41 × 31 tiles; irregular streets on the tile grid (staircase curves that the renderer smooths, roundabouts as rings of road tiles, T-junctions, a cul-de-sac, blocks of different sizes). Because every run now uses one fixed town, the street plan may be hand-authored as data rather than generated; building kinds still come from the seeded mix. The network must stay connected and every place must keep a road entrance.
- **Jams:** a bigger town with the same people thins the traffic. Tune the number of traffic-only residents (today 30) with free distance-rule runs until the share of trips 4 or more steps late, before and during a road closure, is close to today's (about 4% before disruptions and 39% during the closure, seeds 1 to 3). Record the chosen number and the measurements.
- **Scenarios:** re-pin the `stage3` scenario and Scenario A (central closure) and B (edge closure) on the new town by the same rules as before, and check them with free runs.
- **E2:** write Addendum 5 to `docs/e2-patterns-preregistration.md` (the new town, the traffic number, the new placements) before any paid run.
- **Done when:** old runs still rebuild and replay exactly, new runs use the new town, the free checks are recorded in `docs/`, and the backend tests pass.

## After both are merged (owner's go needed)

1. Merge both branches into `main` with the owner's OK.
2. Paid re-runs on the new town, each approved first: the live gate (3 runs), E2 seeds 4 and 5, the memory-off arm (seeds 1 to 3), Scenario A and B. Estimate about $2 to $3 in all, more if the traffic number rises a lot.
3. Re-score P1 to P7; update the vault (decisions, requirements, skeleton) and the report text that describes the town (4.2.4 says roads run in straight lines).
4. Recheck the UAT tester pack wording against the new screens.

## Calls made after the builder check (the owner should check these)

1. **New runs always use the new town.** `POST /api/runs` takes no layout choice; for the new layout it ignores or refuses `map_seed`, `map_width` and `map_height` other than the town's own. Reusing an old-town run opens New Run on the new town with its settings kept and its disruptions dropped, with a one-line note asking to place them again (their tile numbers belong to the old town). Backend tests and `scenarios.py` that pin tile numbers are re-pinned to the new town; tests of the grid generator stay as they are.
2. **A road closure stays a straight run of tiles** (`_is_straight_segment` and the New Run rule are unchanged). The new town therefore keeps straight stretches of at least six tiles on its main roads, with curves and staircases elsewhere, so Scenario A, Scenario B and the pinned scenario can be placed.
3. **Mini towns on the Runs preview and Compare show the run's worst moment** (its peak quarter-day): homes glow and streets heat for that tick only, from that tick's agents and frames, two requests per town. In the Viewer, street heat shows the quarter-day being watched, not a running total.
4. **Handoff order:** the engine session's first commit is the layout data and the `layout` API parameter, with a free sample run on the new town in the database. The frontend session starts with the system, the four screen layouts and the layout-independent parts, and builds the map art once that first commit exists. The two sessions do not both edit the map API.

## Left to the builder

- Shop, office and public building variants and their exact art (owner: does not matter, keep it serious).
- Exact layout of the streets within the decisions above.
- How street heat is smoothed or binned over time, as long as it is computed from the run's frames.
- The replacement for the "most upset block" outline.
- Small interface details (icons, button styles, chart ticks) within the system above.
