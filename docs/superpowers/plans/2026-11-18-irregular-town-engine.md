# Irregular town (engine) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the 31 x 21 grid town with one fixed, hand-authored 41 x 31 town of irregular streets (`map.layout = "town2"`) for every new run, while every stored grid run still rebuilds and replays exactly.

**Architecture:** The street plan is data (`sandbox/domain/town2.py`: rows of characters, street names, place names); `citymap.town2_map()` turns it into an ordinary `CityMap` with building kinds drawn from the seeded mix, and `citymap.build_map(layout, ...)` is the one place that picks grid or town2. The run config records `map.layout` only when it is not the grid, so grid records stay byte-identical. Names are display data read only by `GET /api/map`. Traffic is re-tuned and the scenarios re-pinned with free runs, then recorded in `docs/` and E2 Addendum 5.

**Tech Stack:** Python 3.11 package `sandbox`, FastAPI, Pydantic, SQLite, pytest, ruff (line length 100).

**Spec:** `docs/superpowers/specs/2026-11-18-redesign-and-town-design.md` (Piece 2, the shared contract, calls 1, 2 and 4, "Town size picker: Removed").

## Global Constraints

- Work on this session's branch (create it from `main` after `git fetch` and an ahead/behind check, e.g. `town2-engine`). Commit there only; never commit on `main`, never `git push`, never add a `Co-Authored-By` or any Claude line. First line of a commit says what changed.
- No paid AI call, no API key read. Runs in this plan use decider `none` or `rule` (tests may use `scripted`).
- Reproducibility (NFR-01): "every stored run must still rebuild its own town from its config and replay exactly. Runs recorded on the grid town keep the grid town." So: `generate_map` is untouched; a grid config record is unchanged (no `layout` key); do not bump `__version__`, `CONFIG_VERSION`, `STATE_VERSION`, `frames.VERSION` or `db.SCHEMA_VERSION`.
- `map.layout`: `"grid"` (every run so far; absent means grid) or `"town2"`.
- The town: about 41 x 31 tiles; "curved and uneven streets, roundabouts, T-junctions, a cul-de-sac, blocks of different sizes"; "roundabouts as rings of road tiles"; "the network must stay connected and every place must keep a road entrance"; "building kinds still come from the seeded mix" (map seed 1).
- "A road closure stays a straight run of tiles" (`_is_straight_segment` unchanged); "main roads keep straight stretches of at least six tiles".
- `GET /api/map` gains `layout`; response keeps `width`, `height`, `tiles`, `places`; `block` becomes optional; names come back as optional `streets` (name plus its road tiles) and `name` on named places; "the grid town returns none".
- "Names never enter the AI prompt, so they cannot change any result."
- "New runs always use the new town. `POST /api/runs` takes no layout choice"; it refuses `map_seed`, `map_width`, `map_height` other than the town's own (1, 41, 31).
- Traffic tuning target: trips 4 or more steps late "close to today's (about 4% before disruptions and 39% during the closure, seeds 1 to 3)", free distance-rule runs.
- E2 Addendum 5 is written before any paid run.
- Frontend files are out of scope except `frontend/src/generated/types.ts`, which only `scripts/gen_types.py` writes.
- Commands run from the repo root with `.venv/Scripts/python.exe`; the full suite is `.venv/Scripts/python.exe -m pytest -q` and lint is `.venv/Scripts/python.exe -m ruff check src tests scripts`.

## Review Focus

- A stored grid run (record with `"block": 10`, or a pre-2026-11-06 record with no block, meaning 41 x 31 every 5) must rebuild the same town and replay to the same fingerprint: pinned in Task 2 (round trip, replay) and Task 4 (`test_run.py` keeps `COMMITTED_FINGERPRINT` on an explicit grid config).
- Any edit to `town2.ROWS` after a town2 run is stored silently breaks that run's replay: `TOWN2_FINGERPRINT` is pinned in Task 1, and the docstring forbids edits.
- The pre-redesign frontend's requests: `POST /api/runs` with `map_width: 31` must be a clear 400 `setup: ...` with nothing stored (Task 4), and `GET /api/map` for town2 with `block=5` must be a 400, not a silently wrong map (Task 3).
- A home with no workplace within `WORK_RADIUS` (36) road tiles makes every new run fail setup: Task 1 checks every home on town2.
- Street or place names reaching the engine or a prompt: Task 3's static test keeps `STREETS` and `PLACE_NAMES` out of every module but `api/app.py` and `domain/town2.py`.

---

## File structure

| File | Change | Responsibility |
|---|---|---|
| `src/sandbox/domain/town2.py` | create | The street plan as data: `ROWS`, `STREETS`, `PLACE_NAMES`. No imports, no logic. |
| `src/sandbox/domain/citymap.py` | modify | `LAYOUTS`, `TOWN_LAYOUT`, `TOWN2_*`, `town2_map()`, `build_map()`; Task 4 renames `TOWN_WIDTH/HEIGHT/BLOCK` to `GRID_*`. |
| `src/sandbox/runner/run.py` | modify | `RunConfig.map_layout`, the config record, `run_config_from_record`, `_generate` via `build_map`; defaults switch in Task 4, traffic in Task 5. |
| `src/sandbox/api/schemas.py`, `api/app.py`, `api/jobs.py` | modify | `GET /api/map?layout=`, names, optional `block`; POST refuses other map settings. |
| `src/sandbox/runner/scenarios.py` | modify | Re-pinned `stage3`/`stage3-dev`, new `scenario-a`, `scenario-b`. |
| `src/sandbox/runner/__main__.py`, `runner/e2.py` | modify | CLI drops map flags; E2 requires town2 and the new traffic number. |
| `scripts/town2_checks.py` | create | Free tuning and scenario checks; writes `docs/town2-checks.json`. |
| `tests/town2_rules.py` | create | The placement rules as functions (shared by tests and the sample run). |
| `tests/test_town2.py`, `tests/test_town2_checks.py` | create | Layout and script tests. |
| `docs/town2-runs.md` | create | Layout picture, tuning table, pins, free checks. |
| `docs/stage3-scenario.md`, `docs/e2-patterns-preregistration.md` | modify | Amendment and Addendum 5. |

---

### Task 1: The town2 layout as data and its builder

**Files:**
- Create: `src/sandbox/domain/town2.py`
- Modify: `src/sandbox/domain/citymap.py` (after `generate_map`, before `_orthogonal`)
- Create: `tests/town2_rules.py`
- Test: `tests/test_town2.py`

**Interfaces:**
- Consumes: `citymap.generate_map`, `_orthogonal`, `_check`, `KIND_WEIGHTS`, `rng.stream`; `disruptions.Disruption`, `DisruptionType`, `PlacementError`; `runner.run.validate_placements`; `routine.road_distances`, `distance_to`, `UNREACHABLE`, `WORK_RADIUS`.
- Produces:
  - `town2.ROWS: tuple[str, ...]` (31 strings of 41 chars), `town2.STREETS: dict[str, str]` (road letter to street name), `town2.PLACE_NAMES: dict[tuple[int, int], tuple[str, str]]` (lot (x, y) to (name, kind on map seed 1)).
  - `citymap.LAYOUTS = ("grid", "town2")`, `citymap.TOWN_LAYOUT = "town2"`, `citymap.TOWN2_WIDTH, TOWN2_HEIGHT, TOWN2_SEED = 41, 31, 1`.
  - `citymap.town2_map() -> CityMap`
  - `citymap.build_map(layout: str, seed: int, width: int, height: int, block: int | None) -> CityMap`
  - `tests/town2_rules.py`: `stage3_pins(city: CityMap) -> tuple[int, int, tuple[int, int, int]]` (roadblock tile, construction place id, closure tiles), `scenario_a_tiles(city: CityMap) -> tuple[int, int, int, int]`, `scenario_b_tiles(city: CityMap) -> tuple[int, int, int, int]`.

- [x] **Step 1: Write the placement rules in `tests/town2_rules.py`**

These are the rules the grid pins were made by (docs/stage3-scenario.md, docs/town-31x21-runs.md), written once so Task 4 pins by rule. Centre `c = (width // 2, height // 2)`; "nearest" is Manhattan distance, ties to the lower tile or place id. Each function validates with `validate_placements` and raises `AssertionError("no <name> placement")` when nothing fits.
- `stage3_pins`: roadblock = road tile nearest `c` (severity 0.8, ticks 8-47); construction = the WORK place whose building is nearest `c` among those at least 6 from the roadblock (0.6, ticks 30-89); closure = for `x` in `c.x + 1 .. width - 1`, the first `(x, c.y - 3), (x, c.y - 2), (x, c.y - 1)` that are all road and pass `validate_placements` with the other two (0.9, ticks 60-89).
- `scenario_a_tiles`: from the roadblock `(x0, y0)`, the horizontal run `x0 - 2 .. x0 + 1` on `y0` if all road and valid alone, else the vertical run `y0 - 2 .. y0 + 1` on `x0` (road closure, 0.8, ticks 8-47).
- `scenario_b_tiles`: from the road tile nearest `(0, 0)`, the vertical run of four downwards, else the horizontal run of four rightwards, first that is all road and valid alone (same timing).

- [x] **Step 2: Write the failing tests in `tests/test_town2.py`**

```python
from town2_rules import scenario_a_tiles, scenario_b_tiles, stage3_pins

TOWN2_FINGERPRINT = "set in Step 6"
CITY = town2_map()

def test_town2_is_41_by_31_and_matches_its_pinned_fingerprint():
    assert (CITY.width, CITY.height) == (TOWN2_WIDTH, TOWN2_HEIGHT) == (41, 31)
    assert town2_map() == CITY and CITY.fingerprint() == TOWN2_FINGERPRINT

def test_rows_hold_only_street_letters_lots_and_open_ground():
    assert len(ROWS) == 31 and all(len(r) == 41 for r in ROWS)
    assert set("".join(ROWS)) <= set(string.ascii_uppercase) | {".", " "}
    assert {ch for r in ROWS for ch in r if ch.isupper()} == set(STREETS)
    assert len(set(STREETS.values())) == len(STREETS)

def test_roads_connected_and_every_lot_is_a_place_with_a_road_entrance():
    lots = {CITY.tile(x, y) for y, r in enumerate(ROWS) for x, ch in enumerate(r) if ch == "."}
    assert CITY.is_connected() and {p.building for p in CITY.places} == lots
    for p in CITY.places:
        assert p.entrances and all(e in CITY.roads and e in CITY.neighbours(p.building) for e in p.entrances)

def test_the_centre_is_a_road_tile():
    assert CITY.tile(20, 15) in CITY.roads

def test_the_town_has_roundabouts_t_junctions_and_a_cul_de_sac():
    # a roundabout: an open-ground tile whose 8 surrounding tiles are all road
    assert len(roundabout_centres(CITY)) >= 2
    degrees = [len(CITY.road_neighbours(t)) for t in CITY.roads]
    assert 3 in degrees and 1 in degrees

def test_main_roads_keep_straight_stretches_of_six():
    assert sum(n >= 6 for n in straight_runs(CITY, horizontal=True)) >= 2
    assert sum(n >= 6 for n in straight_runs(CITY, horizontal=False)) >= 2

def test_every_home_has_a_workplace_within_reach():
    works = CITY.places_of(PlaceKind.WORK)
    for home in CITY.places_of(PlaceKind.HOME):
        field = road_distances(CITY, home.entrances)
        assert min(distance_to(field, w) for w in works) <= WORK_RADIUS, home.place_id

def test_all_five_kinds_are_drawn_and_named_places_have_their_stated_kind():
    assert {p.kind for p in CITY.places} == set(PlaceKind)
    by_tile = {p.building: p for p in CITY.places}
    for (x, y), (name, kind) in PLACE_NAMES.items():
        assert by_tile[CITY.tile(x, y)].kind.value == kind, name
    names = [n for n, _ in PLACE_NAMES.values()] + list(STREETS.values())
    assert len(names) == len(set(names))

def test_build_map_dispatches_and_refuses_other_town2_settings():
    assert build_map("grid", 1, 31, 21, 10) == generate_map(1, 31, 21, 10)
    assert build_map("town2", 1, 41, 31, None) == CITY
    for bad in (("town2", 2, 41, 31, None), ("town2", 1, 31, 21, None),
                ("town2", 1, 41, 31, 10), ("town3", 1, 41, 31, None)):
        with pytest.raises(MapError):
            build_map(*bad)

def test_the_rules_reproduce_the_grid_pins():
    grid = generate_map(1, 31, 21, 10)
    assert stage3_pins(grid) == (325, 77, (237, 268, 299))
    assert scenario_a_tiles(grid) == (323, 324, 325, 326)
    assert scenario_b_tiles(grid) == (0, 31, 62, 93)

def test_the_rules_place_on_town2():
    roadblock, _, _ = stage3_pins(CITY)
    assert roadblock == CITY.tile(20, 15)
    scenario_a_tiles(CITY), scenario_b_tiles(CITY)  # raise if no valid placement
```

`roundabout_centres(city) -> list[int]` and `straight_runs(city, horizontal: bool) -> list[int]` (lengths of maximal straight road runs along rows or columns) are small helpers in the test file.

- [x] **Step 3: Run to see them fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_town2.py -q`
Expected: collection error, `ImportError: cannot import name 'town2_map'`.

- [x] **Step 4: Author `src/sandbox/domain/town2.py`**

Module docstring: the town new runs use (2026-11-18); the character key ('A'-'Z' a road tile of that street, '.' a building lot whose kind comes from the seeded mix, ' ' open ground with no place); names are display data that only the API reads and never enter a prompt; never edit `ROWS` once a run on this town is stored (NFR-01, fingerprint pinned in tests).

Layout rules (the drawing is the builder's call within these): road at the centre (20, 15); at least two 3 x 3 roundabout rings with open ground in the middle, each ring its own street letter; at least one T-junction and one cul-de-sac (a "... Close"); some streets as staircase curves (one step at a time on the grid), main roads with straight stretches of six or more; blocks of different sizes; lots line the street frontages, block interiors stay open ground (the renderer draws gardens there). Invented, generic street names (for example Elm Road, Mill Lane); 6 to 10 named key places (parks, a school or hall, the main shops), whose kinds are read off the first build on map seed 1.

- [x] **Step 5: Implement `town2_map()` and `build_map(...)` in `citymap.py`**

`town2_map`: letters become `Tile.ROAD`, '.' `Tile.BUILDING`, ' ' `Tile.EMPTY`; lots in tile order become places with entrances from `_orthogonal` that are road (a lot with none raises `MapError`), kinds drawn from `stream(TOWN2_SEED, "map")` exactly as `generate_map` draws them; then `_check`. `build_map`: `"grid"` calls `generate_map(seed, width=width, height=height, block=block)`; `"town2"` returns `town2_map()` only when `(seed, width, height, block) == (1, 41, 31, None)`, else `MapError("the town2 layout is 41 x 31 on map seed 1 with no block size")`; any other layout is a `MapError`. `generate_map` is not touched.

- [x] **Step 6: Pin the fingerprint**

Run: `.venv/Scripts/python.exe -c "from sandbox.domain.citymap import town2_map; print(town2_map().fingerprint())"`
Paste the printed hash into `TOWN2_FINGERPRINT`. If `test_the_rules_reproduce_the_grid_pins` fails only on the construction place, change that rule's "nearest the centre" to straight-line distance and say so in its docstring; change nothing else to fit.

- [x] **Step 7: Run the tests**

Run: `.venv/Scripts/python.exe -m pytest tests/test_town2.py tests/test_citymap.py -q`
Expected: all pass (`test_citymap.py` unchanged and green shows the grid is untouched).

- [x] **Step 8: Commit on this session's branch**

```bash
git add src/sandbox/domain/town2.py src/sandbox/domain/citymap.py tests/town2_rules.py tests/test_town2.py
git commit -m "Add the hand-authored 41 x 31 town2 layout and build_map"
```

---

### Task 2: `map.layout` in the run config

**Files:**
- Modify: `src/sandbox/runner/run.py` (`RunConfig` ~152-209, `config_dict` ~239-266, `run_config_from_record` ~292-317, `_generate` ~356-360)
- Test: `tests/test_run.py`, `tests/test_decision_loop.py`

**Interfaces:**
- Consumes: `build_map`, `LAYOUTS` (Task 1).
- Produces: `RunConfig.map_layout: str = "grid"` (Task 4 switches the default), `RunConfig.map_block: int | None = TOWN_BLOCK`. Record `map` is `{"seed", "width", "height", "block"}` for grid (as today) and `{"layout": "town2", "seed", "width", "height"}` for town2.

- [x] **Step 1: Write the failing tests**

In `tests/test_run.py`:

```python
GRID31 = dict(map_layout="grid", map_width=31, map_height=21, map_block=10)
TOWN2 = dict(map_layout="town2", map_width=41, map_height=31, map_block=None)

def test_a_grid_record_is_unchanged_and_round_trips():
    cfg = RunConfig(**GRID31); sha = run._file_sha256(cfg.respondents_path)
    record = run.config_dict(cfg, sha)
    assert record["map"] == {"seed": 1, "width": 31, "height": 21, "block": 10}
    assert run.config_dict(run.run_config_from_record(record), sha) == record

def test_a_town2_record_names_its_layout_and_has_no_block():
    cfg = RunConfig(**TOWN2); sha = run._file_sha256(cfg.respondents_path)
    record = run.config_dict(cfg, sha)
    assert record["map"] == {"layout": "town2", "seed": 1, "width": 41, "height": 31}
    assert run.config_dict(run.run_config_from_record(record), sha) == record
    assert run._generate(record) == town2_map()

@pytest.mark.parametrize("bad", [dict(map_layout="town3"), dict(GRID31, map_block=None),
                                 dict(TOWN2, map_block=10)])
def test_a_config_with_a_wrong_layout_is_refused(bad):
    with pytest.raises(ValueError):
        RunConfig(**bad)

def test_a_town2_run_stores_the_town2_map(db_path):
    start_run(db_path, RunConfig(n_ticks=8, **TOWN2), run_id="t2")
    assert summary(db_path, "t2").status == "complete"
    with readers.open_reader(db_path) as conn:
        stored = conn.execute("SELECT map_fingerprint FROM runs WHERE run_id = 't2'").fetchone()[0]
    assert stored == town2_map().fingerprint()
```

In `tests/test_decision_loop.py` (define the same `GRID31` and `TOWN2` dicts at the top):

```python
@pytest.mark.parametrize("layout", [GRID31, TOWN2], ids=["grid", "town2"])
def test_a_rule_run_replays_to_the_same_fingerprint_on_either_town(db_path, settings, layout):
    cfg = RunConfig(seed=2, n_agents=N_AGENTS, n_ticks=8, n_traffic=30, decider="rule", **layout)
    start_run(db_path, cfg, run_id="src", settings=settings)
    start_run(db_path, replay_config(db_path, "src"), run_id="again", settings=settings)
    a, b = run_row(db_path, "src"), run_row(db_path, "again")
    assert b["status"] == "complete" and a["final_fingerprint"] == b["final_fingerprint"]
    assert json.loads(a["config_json"])["map"] == json.loads(b["config_json"])["map"]
```

- [x] **Step 2: Run to see them fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_run.py tests/test_decision_loop.py -q -k "layout or town2 or round_trips or either_town"`
Expected: FAIL with `TypeError: ... unexpected keyword argument 'map_layout'`.

- [x] **Step 3: Implement in `run.py`**

`RunConfig` gains `map_layout: str = "grid"` and `map_block: int | None = TOWN_BLOCK`; `__post_init__` raises `ValueError` for a layout not in `LAYOUTS`, for grid without a block and for town2 with one. `config_dict` writes `"block"` for grid and `"layout"` for any other layout, nothing else changes. `run_config_from_record` reads `layout = record["map"].get("layout", "grid")` and the block as today for grid, `None` otherwise. `_generate` calls `build_map(layout, seed, width, height, block)` with the same block rule.

- [x] **Step 4: Run the whole suite**

Run: `.venv/Scripts/python.exe -m pytest -q`
Expected: all pass; `COMMITTED_FINGERPRINT` in `test_run.py` unchanged.

- [x] **Step 5: Commit on this session's branch**

```bash
git add src/sandbox/runner/run.py tests/test_run.py tests/test_decision_loop.py
git commit -m "Record map.layout in the run config and rebuild either town from it"
```

---

### Task 3: `GET /api/map?layout=`, names, and the free sample run (handoff)

**Files:**
- Modify: `src/sandbox/api/schemas.py` (`MapPlace`, `MapView`, `EXPORTED_MODELS`, a `Layout` literal)
- Modify: `src/sandbox/api/app.py` (`get_map` ~198-223)
- Modify: `src/sandbox/api/jobs.py` (`city_for` ~63-68 and its two callers)
- Regenerate: `frontend/src/generated/types.ts`
- Test: `tests/test_api.py`, `tests/test_api_product.py` (the two map-size tests' `GET /api/map` calls add `"layout": "grid"`; Task 4 rewrites them)

**Interfaces:**
- Consumes: `build_map`, `town2_map`, `TOWN_LAYOUT`, `TOWN2_*`, `LAYOUTS`, `town2.STREETS`, `town2.ROWS`, `town2.PLACE_NAMES`; `stage3_pins` (sample run only).
- Produces:
  - `schemas.Layout = Literal["grid", "town2"]`
  - `schemas.MapStreet(name: str, tiles: list[int])`, exported.
  - `MapPlace.name: str | None = None`; `MapView.block: int | None = None`; `MapView.streets: list[MapStreet] | None = None`.
  - `GET /api/map?layout=grid|town2&seed=&width=&height=&block=` (default layout `town2`), served with `response_model_exclude_none=True`.
  - `jobs.city_for(layout: str, map_seed: int, width: int, height: int, block: int | None) -> CityMap` (cached).
  - `ModelList.default_traffic: int` on `GET /api/models`, read from `RunRequest`'s `traffic` default (so it follows Task 5's tuned N with no further change). Test: `client.get("/api/models").json()["default_traffic"] == RunRequest().traffic`.
  - A stored run `run-town2-sample` in the configured database.

- [x] **Step 1: Write the failing tests in `tests/test_api.py`**

Replace `test_map_matches_the_generated_map` with:

```python
def test_map_defaults_to_town2_with_street_and_place_names():
    body = TestClient(create_app()).get("/api/map").json()
    town = town2_map()
    assert set(body) == {"width", "height", "tiles", "places", "streets"}
    assert (body["width"], body["height"]) == (41, 31) and body["tiles"] == [int(t) for t in town.tiles]
    letters = {ch: [] for ch in STREETS}
    for i, ch in enumerate("".join(ROWS)):
        if ch in letters:
            letters[ch].append(i)
    assert body["streets"] == [{"name": STREETS[k], "tiles": v} for k, v in letters.items()]
    named = {town.tile(x, y): n for (x, y), (n, _) in PLACE_NAMES.items()}
    assert {p["building"]: p["name"] for p in body["places"] if "name" in p} == named

@pytest.mark.parametrize(("params", "city"), [
    ({"layout": "grid", "seed": 1, "width": 31, "height": 21, "block": 10}, generate_map(1, 31, 21, 10)),
    ({"layout": "grid", "seed": 1, "width": 41, "height": 31, "block": 5}, generate_map(1)),
])
def test_an_old_run_gets_its_grid_map_exactly_as_before(params, city):
    body = TestClient(create_app()).get("/api/map", params=params).json()
    assert set(body) == {"width", "height", "block", "tiles", "places"}
    assert body["tiles"] == [int(t) for t in city.tiles] and body["block"] == params["block"]
    assert all(set(p) == {"place_id", "kind", "building", "entrances"} for p in body["places"])

@pytest.mark.parametrize("params", [{"seed": 2}, {"width": 31}, {"block": 5}])
def test_town2_map_refuses_other_settings(params):
    r = TestClient(create_app()).get("/api/map", params={"layout": "town2", **params})
    assert r.status_code == 400 and r.json()["detail"].startswith("setup: ")

def test_an_unknown_layout_is_a_422():
    assert TestClient(create_app()).get("/api/map", params={"layout": "town3"}).status_code == 422

def test_names_never_reach_the_engine():
    """Only the API reads the names, so they cannot reach a prompt or a result."""
    src = Path(sandbox.__file__).parent
    allowed = {src / "api" / "app.py", src / "domain" / "town2.py"}
    for path in src.rglob("*.py"):
        if path not in allowed:
            text = path.read_text(encoding="utf-8")
            assert "STREETS" not in text and "PLACE_NAMES" not in text, path
```

Add `(schemas.Layout, set(LAYOUTS))` to the parameters of `test_api_literals_match_the_engine_enums`.

- [x] **Step 2: Run to see them fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_api.py -q -k "map or names or literals"`
Expected: FAIL (`AttributeError: ... 'Layout'` and the old grid default).

- [x] **Step 3: Implement**

`get_map(seed=1, width: int | None = None, height: int | None = None, block: int | None = None, layout: Layout = TOWN_LAYOUT)` with the existing `Query` bounds. Grid fills missing values with `TOWN_WIDTH`, `TOWN_HEIGHT`, `TOWN_BLOCK` (as today); town2 fills missing width and height with `TOWN2_WIDTH`, `TOWN2_HEIGHT` and passes `block` as given, so `build_map` refuses anything else with `MapError`, returned as 400 `setup: ...` like today. For town2, `streets` lists each `STREETS` letter in dict order with its road tiles ascending (from `ROWS`), and a place whose building is a `PLACE_NAMES` lot gets that name; `block` is `None`. `jobs.city_for` gains `layout` first and calls `build_map`; `run_config` passes `"grid"` and `TOWN_BLOCK`, `check_request` passes `config.map_layout` and `config.map_block`. `MapView.block` description: "Grid towns only: a road runs every `block` tiles."; `streets` and `name`: "Display only, town2; never part of a run or a prompt."

- [x] **Step 4: Regenerate the types and run the API tests**

Run: `.venv/Scripts/python.exe scripts/gen_types.py && .venv/Scripts/python.exe -m pytest tests/test_api.py tests/test_api_product.py tests/test_types.py -q`
Expected: all pass (`test_api_product.py` still on the grid default for POST until Task 4).

- [x] **Step 5: Commit on this session's branch**

```bash
git add src/sandbox/api tests/test_api.py tests/test_api_product.py frontend/src/generated/types.ts
git commit -m "Serve the town2 map with street and place names from GET /api/map?layout="
```

- [x] **Step 6: Make the free sample run on town2 in the configured database**

```bash
.venv/Scripts/python.exe - <<'EOF'
import sys; sys.path.insert(0, "tests")
from contextlib import closing
from town2_rules import stage3_pins
from sandbox.domain.citymap import town2_map
from sandbox.domain.disruptions import Disruption, DisruptionType as K
from sandbox.runner.db import connect_writer, resolve_db_path, set_run_name
from sandbox.runner.run import RunConfig, start_run
from sandbox.settings import Settings
settings = Settings(_env_file=None)  # no key is loaded; the default database data/sandbox.db
rb, cn, cl = stage3_pins(town2_map())
ds = (Disruption(0, K.ROADBLOCK, 0.8, 8, 40, (rb,)), Disruption(1, K.CONSTRUCTION, 0.6, 30, 60, (), cn),
      Disruption(2, K.ROAD_CLOSURE, 0.9, 60, 30, cl))
cfg = RunConfig(seed=1, n_agents=40, n_traffic=30, n_ticks=120, map_layout="town2", map_width=41,
                map_height=31, map_block=None, disruptions=ds, decider="rule")
path = resolve_db_path(settings.database_path)
print(start_run(path, cfg, run_id="run-town2-sample", settings=settings))
with closing(connect_writer(path)) as c:
    set_run_name(c, "run-town2-sample", "Town2 sample (free, rule-based)")
EOF
```

Expected: prints `run-town2-sample`; no network call (decider `rule`). If the owner's `.env` sets `DATABASE_PATH`, use that path instead of the default.

- [x] **Step 7: Check what the frontend will read**

```bash
.venv/Scripts/python.exe - <<'EOF'
from pathlib import Path
from fastapi.testclient import TestClient
from sandbox.api.app import create_app
from sandbox.runner import readers
with readers.open_reader(Path("data/sandbox.db")) as conn:
    s = readers.run_summary(conn, "run-town2-sample")
print(s.status, s.config["map"])
m = TestClient(create_app()).get("/api/map", params={"layout": "town2"}).json()  # no lifespan
print(m["width"], m["height"], "block" in m, len(m["streets"]))
EOF
```

Expected: `complete {'height': 31, 'layout': 'town2', 'seed': 1, 'width': 41}` then `41 31 False <number of streets>`.

- [x] **Step 8: Hand off**

Tell the owner (for the frontend session): the commit hash of Step 5, the run id `run-town2-sample`, and the contract as built: `GET /api/map?layout=` (default `town2`; for a stored run pass `config.map.layout ?? "grid"` and, for grid only, its `width`, `height`, `block`); town2 responses have no `block`, add `streets` and `name`; the layout is in `config.map.layout` (absent = grid); after Task 4, `POST /api/runs` refuses `map_seed`, `map_width`, `map_height` other than 1, 41, 31; after Task 5 the traffic-only default changes from 30.

---

### Task 4: Re-pin the scenarios and make town2 the default for new runs

**Files:**
- Modify: `src/sandbox/domain/citymap.py` (rename `TOWN_WIDTH, TOWN_HEIGHT, TOWN_BLOCK` to `GRID_WIDTH, GRID_HEIGHT, GRID_BLOCK`, comment: the grid town runs used 2026-11-06 to 2026-11-18), and every importer (`api/app.py`, `api/jobs.py`, `api/schemas.py`, `runner/run.py`, `runner/__main__.py`)
- Modify: `src/sandbox/runner/run.py` (`RunConfig` map defaults)
- Modify: `src/sandbox/runner/scenarios.py`
- Modify: `src/sandbox/api/schemas.py` (`RunRequest.map_seed/map_width/map_height`), `src/sandbox/api/jobs.py` (`run_config`, `check_request`)
- Modify: `src/sandbox/runner/__main__.py` (drop `--map-seed`, `--map-width`, `--map-height`)
- Modify: `src/sandbox/runner/e2.py` (`E2_LAYOUT`)
- Regenerate: `frontend/src/generated/types.ts`
- Test: `tests/test_scenarios.py`, `tests/test_api.py`, `tests/test_api_product.py`, `tests/test_decision_loop.py`, `tests/test_resume.py`, `tests/test_run.py`, `tests/test_e2.py`

**Interfaces:**
- Consumes: `stage3_pins`, `scenario_a_tiles`, `scenario_b_tiles`, `town2_map`, `TOWN_LAYOUT`, `TOWN2_*`.
- Produces:
  - `RunConfig` defaults `map_layout=TOWN_LAYOUT, map_seed=1, map_width=TOWN2_WIDTH, map_height=TOWN2_HEIGHT, map_block=None`.
  - `scenarios.ROADBLOCK_TILE`, `CONSTRUCTION_PLACE`, `CLOSURE_TILES` (town2), `SCENARIO_A_TILES`, `SCENARIO_B_TILES`; `SCENARIOS` keys `stage3`, `stage3-dev`, `scenario-a`, `scenario-b`; `scenario-a`/`-b` are `(120, (Disruption(0, ROAD_CLOSURE, 0.8, 8, 40, tiles),))`.
  - `RunRequest.map_seed/map_width/map_height: int | None = None`.
  - `e2.E2_LAYOUT = "town2"`.

- [x] **Step 1: Re-pin the tests (they fail until Step 4)**

- `test_scenarios.py`: `CITY = town2_map()`; replace `test_pinned_placements_are_the_documented_ones` with `test_pinned_placements_follow_the_rules`: `(ROADBLOCK_TILE, CONSTRUCTION_PLACE, CLOSURE_TILES) == stage3_pins(CITY)`, `SCENARIO_A_TILES == scenario_a_tiles(CITY)`, `SCENARIO_B_TILES == scenario_b_tiles(CITY)`, `CITY.xy(ROADBLOCK_TILE) == (20, 15)`. The parametrized validity test then covers all four scenarios.
- `test_api.py`, `test_api_product.py`, `test_resume.py`, `test_decision_loop.py`: `CITY = town2_map()`; every `CITY.tile(15, 10)` becomes `ROADBLOCK_TILE`. In `test_api_product.py`, `CLOSURE["tiles"] = list(CLOSURE_TILES)` and `bent = [CLOSURE_TILES[0], ROADBLOCK_TILE]`. In `test_decision_loop._scenario`, scan `x in range(cx - 6, cx + 7)`, `y in range(cy - 5, cy + 6)` with `cx, cy = CITY.xy(ROADBLOCK_TILE)` (the same window around the centre as before).
- `test_run.py`: `CONFIG` becomes the explicit grid config `RunConfig(seed=1, n_agents=40, n_traffic=30, n_ticks=120, disruptions=(ROADBLOCK,), **GRID31)` with `CITY = generate_map(1, 31, 21, 10)`, so `COMMITTED_FINGERPRINT` stays and keeps proving NFR-01. Add `test_a_town2_run_matches_its_committed_fingerprint`: `RunConfig(seed=1, n_agents=40, n_traffic=30, n_ticks=120, disruptions=(Disruption(0, DisruptionType.ROADBLOCK, 0.8, 4, 24, (ROADBLOCK_TILE,)),))` completes with `TOWN2_COMMITTED_FINGERPRINT` (pasted from its first run, as Task 1 Step 6). In `test_cli_run_and_export` add `assert summary(db, "cli").config["map"]["layout"] == "town2"`.
- `test_api_product.py`: replace the two map-size tests with:

```python
@pytest.mark.parametrize(("width", "height"), [(21, 21), (41, 31)])
def test_a_grid_map_size_reaches_the_map(client, width, height):
    body = client.get("/api/map", params={"layout": "grid", "width": width, "height": height}).json()
    assert (body["width"], body["height"], len(body["tiles"])) == (width, height, width * height)

def test_new_runs_use_the_fixed_town(client):
    for extra in ({}, {"map_seed": 1, "map_width": 41, "map_height": 31}):
        run = wait_for(client, start(client, disruptions=[], ticks=4, **extra))
        assert run["status"] == "complete"
        assert run["config"]["map"] == {"layout": "town2", "seed": 1, "width": 41, "height": 31}

@pytest.mark.parametrize("extra", [{"map_width": 31}, {"map_height": 21}, {"map_seed": 2}])
def test_other_map_settings_are_refused_and_nothing_is_stored(client, extra):
    r = client.post("/api/runs", json={**SHORT, **extra})
    assert r.status_code == 400 and r.json()["detail"].startswith("setup: ")
    assert next(iter(extra)) in r.json()["detail"] and client.get("/api/runs").json() == []

def test_a_grid_size_the_grid_cannot_make_is_refused(client):
    assert client.get("/api/map", params={"layout": "grid", "width": 33}).status_code == 400
```

- `test_e2.py`: `test_a_grid_town_run_is_not_e2_data`: insert a `runs` row (as `test_a_replay_takes_its_cost...` does) whose `config_json` is the scripted run's record with `map = {"seed": 1, "width": 31, "height": 21, "block": 10}`; `"grid: on the grid town, not town2"` is in `data_problems(conn, ["grid"])`.

- [x] **Step 2: Run to see them fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_scenarios.py tests/test_api_product.py -q`
Expected: FAIL (`ImportError: SCENARIO_A_TILES`; the POST tests get 400 or the grid config).

- [x] **Step 3: Pin the scenarios by rule**

Run: `.venv/Scripts/python.exe -c "import sys; sys.path.insert(0, 'tests'); from town2_rules import *; from sandbox.domain.citymap import town2_map as t; c = t(); print(stage3_pins(c), scenario_a_tiles(c), scenario_b_tiles(c), [c.xy(x) for x in scenario_b_tiles(c)])"`
Write the printed values into `scenarios.py` as constants (not computed at import). Rewrite the module docstring: each placement with tile, (x, y) and rule, the 31 x 21 pins (325, 77, 237/268/299) kept as history, and A and B as "UAT recordings: one four-tile road closure, severity 0.8, ticks 8-47".

- [x] **Step 4: Implement the switch**

`RunConfig` defaults as in Interfaces. `jobs.run_config` no longer builds a city; it refuses any of `map_seed`, `map_width`, `map_height` that is given and differs from 1, 41, 31 with `RequestError("setup: new runs use the fixed 41 x 31 town on map seed 1; leave out " + names)`, and builds `RunConfig` without map arguments. `RunRequest` map fields become `int | None = Field(default=None, ...)`, description "Leave out: new runs use the fixed town (only 1, 41 and 31 are accepted)". The CLI drops the three map flags; `--roadblock` bounds use `TOWN2_WIDTH`, `TOWN2_HEIGHT`; the `--scenario` map check goes. `e2.data_problems` adds a problem `f"{run_id}: on the {layout} town, not {E2_LAYOUT}"` when `record["map"].get("layout", "grid") != E2_LAYOUT`. Rename the grid constants.

- [x] **Step 5: Regenerate types and run everything**

Run: `.venv/Scripts/python.exe scripts/gen_types.py && .venv/Scripts/python.exe -m pytest -q && .venv/Scripts/python.exe -m ruff check src tests scripts`
Expected: all pass, ruff clean. A further failure in a test that pins a grid-specific count (for example in `test_review_fixes.py` or `test_gate_checks.py`) is re-pinned from the town2 run with its docstring's numbers updated; never by loosening the assertion. Report each such change in the commit body.

- [x] **Step 6: Commit on this session's branch**

```bash
git add src tests frontend/src/generated/types.ts
git commit -m "Make town2 the town for every new run and re-pin the scenarios on it"
```

---

### Task 5: Tune the number of traffic-only residents

**Files:**
- Create: `scripts/town2_checks.py`
- Test: `tests/test_town2_checks.py`
- Modify: `src/sandbox/runner/run.py` (`RunConfig.n_traffic`), `src/sandbox/api/schemas.py` (`RunRequest.traffic` default), `src/sandbox/runner/__main__.py` (`--traffic` default), `src/sandbox/runner/e2.py` (`E2_TRAFFIC`)
- Create: `docs/town2-runs.md` (tuning section), `docs/town2-checks.json` (written by the script)

**Interfaces:**
- Consumes: `RunConfig`, `start_run`, `scenario("stage3")`, `analysis.mean_index(conn, run_id, ticks)`, `readers.open_reader`, `GRID_*`.
- Produces (in `scripts/town2_checks.py`):
  - `SEEDS = (1, 2, 3)`, `CANDIDATES = (30, 40, 50, 60, 70, 80, 90, 100)`, `WINDOWS = {"before": (0, 7), "day": (8, 119), "closure": (60, 89)}`
  - `GRID_STAGE3: tuple[Disruption, ...]`: the 31 x 21 pins (roadblock 325, 0.8, 8-47; construction place 77, 0.6, 30-89; closure 237/268/299, 0.9, 60-89).
  - `late_shares(conn: sqlite3.Connection, run_id: str) -> dict[str, float | None]`: per window, the share of resident trips (`agent_ticks` rows with `travelled = 1`) with `lost >= 4`; `None` when the window has no trips. Traffic-only agents are in no table, so they never count.
  - `choose_traffic(measured: dict[int, dict[str, float]], reference: dict[str, float]) -> int`: smallest `round(|before - ref| + |closure - ref|, 4)`, ties to the smaller number.
  - `main(argv)` with subcommands `tune` and `scenarios` (Task 6).

- [x] **Step 1: Write the failing tests** (load the script as `tests/test_traffic_experiment.py` does)

```python
def test_choose_traffic_takes_the_closest_and_the_smaller_on_a_tie():
    ref = {"before": 0.04, "closure": 0.39}
    measured = {30: {"before": 0.01, "closure": 0.30}, 40: {"before": 0.03, "closure": 0.37},
                50: {"before": 0.05, "closure": 0.41}, 60: {"before": 0.08, "closure": 0.45}}
    assert tc.choose_traffic(measured, ref) == 40

def test_late_shares_count_resident_trips_four_or_more_steps_late(tmp_path):
    path = tmp_path / "t.db"
    start_run(path, RunConfig(n_ticks=8), run_id="r")
    with readers.open_reader(path) as conn:
        shares = tc.late_shares(conn, "r")
        rows = [r for t in range(8) for r in readers.agent_rows(conn, "r", t) if r.travelled]
    assert shares["before"] == pytest.approx(sum(r.lost >= 4 for r in rows) / len(rows))
    assert shares["day"] is None and shares["closure"] is None
```

- [x] **Step 2: Run to see them fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_town2_checks.py -q`
Expected: FAIL, script file not found.

- [x] **Step 3: Implement `scripts/town2_checks.py`**

Docstring: free (decider `none`, distance rule on, synthetic respondents, no model call); the selection rule above, fixed before any measurement. `tune` makes runs in a fresh `tempfile.mkdtemp()` database: the reference (grid 31 x 21 every 10, `n_traffic=30`, `GRID_STAGE3`, seeds 1-3) and town2 with each candidate (`scenario("stage3")`, seeds 1-3); for each, per-seed and mean `late_shares` and `mean_index(conn, id, (8, 119))`; the target is the reference measured in the same invocation; prints a markdown table and the chosen number; writes the `"tune"` key of `docs/town2-checks.json` (read, update, write). `late_shares` is one `AVG(lost >= 4)` query per window.

- [x] **Step 4: Run the tests**

Run: `.venv/Scripts/python.exe -m pytest tests/test_town2_checks.py -q`
Expected: PASS.

- [x] **Step 5: Tune (free, about 27 runs; run in the background)**

Run: `.venv/Scripts/python.exe scripts/town2_checks.py tune`
Expected: a table with the grid reference row near the recorded values (before 4%, closure 39%, day 24%, index 21.3; docs/town-31x21-runs.md) and one row per candidate, then `chosen: N`. If the reference is more than 1 point off those values, keep going (the target is the measured reference) and say so in the docs. If even 100 stays below the reference, stop and report to the owner (`RunRequest.traffic` allows at most 100).

- [x] **Step 6: Set N everywhere and pin it**

Set `RunConfig.n_traffic`, `RunRequest.traffic` default, the CLI `--traffic` default and `E2_TRAFFIC` to N (update the `RunConfig` comment: "30 until 2026-11-18; N since, tuned on town2"). Add to `tests/test_town2_checks.py`, with N written as the literal number:

```python
def test_the_traffic_defaults_agree():
    assert RunConfig().n_traffic == RunRequest().traffic == E2_TRAFFIC == N
    assert _parser().parse_args(["run"]).traffic == N
```

- [x] **Step 7: Record and verify**

Create `docs/town2-runs.md` with a "Traffic-only residents" section: the rule, the table from Step 5, the chosen N, commit and date. Run: `.venv/Scripts/python.exe scripts/gen_types.py && .venv/Scripts/python.exe -m pytest -q`. Expected: all pass (pinned fingerprints set `n_traffic=30` explicitly, so none move).

- [x] **Step 8: Commit on this session's branch**

```bash
git add scripts/town2_checks.py tests/test_town2_checks.py src docs/town2-runs.md docs/town2-checks.json frontend/src/generated/types.ts
git commit -m "Tune traffic-only residents to N on town2 with free distance-rule runs"
```

---

### Task 6: Free scenario checks, replay check, and the written record

**Files:**
- Modify: `scripts/town2_checks.py` (`scenarios` subcommand), `tests/test_town2_checks.py`
- Modify: `docs/town2-runs.md`, `docs/stage3-scenario.md`, `docs/e2-patterns-preregistration.md`, `docs/town2-checks.json`

**Interfaces:**
- Consumes: `scenario("stage3" | "scenario-a" | "scenario-b")`, `late_shares`, `mean_index`, the defaults of Task 5.
- Produces: `scenario_checks(db_path: Path) -> dict` and the `"scenarios"` key of `docs/town2-checks.json`.

- [x] **Step 1: Write the failing test**

```python
def test_the_scenario_checks_name_every_scenario(monkeypatch, tmp_path):
    monkeypatch.setattr(tc, "TICKS", 8)  # the run length scenario_checks uses; 120 in real use
    result = tc.scenario_checks(tmp_path / "s.db")
    assert set(result) == {"scenario-a", "scenario-b", "none", "stage3"}
    assert set(result["stage3"]) == {"1", "2", "3"}
```

- [x] **Step 2: Run to see it fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_town2_checks.py -q -k scenario_checks`
Expected: FAIL, `AttributeError: scenario_checks`.

- [x] **Step 3: Implement `scenario_checks`**

Seed 1, default `RunConfig` (town2, N): `scenario-a`, `scenario-b` and no disruption, each with `mean_index` over ticks 8-47 ("index during the closure", as docs/town-31x21-runs.md); `stage3` seeds 1-3 with `mean_index` 8-119 and `late_shares`. `TICKS = 120` module constant; windows past the run end give `None`. The `scenarios` subcommand prints the table and writes its key.

- [x] **Step 4: Run the tests, then the free check**

Run: `.venv/Scripts/python.exe -m pytest tests/test_town2_checks.py -q && .venv/Scripts/python.exe scripts/town2_checks.py scenarios`
Expected: tests pass; the check prints A, B and none indexes and expects A > B > none, as on the 31 x 21 town (23.0, 9.7, 5.2 with 60 traffic-only). If the order differs, stop and report it to the owner; do not change a rule, a pin or the layout to fix it.

- [x] **Step 5: Check that an old run still replays exactly (free)**

Pick the newest complete grid run with decider `live` whose `code_version` equals this code's `CODE_VERSION`:

```bash
cp data/sandbox.db "$TMP/replay-check.db"
sqlite3 "$TMP/replay-check.db" "SELECT run_id, final_fingerprint FROM runs WHERE status = 'complete' AND json_extract(config_json, '$.decision.decider') = 'live' AND json_extract(config_json, '$.map.layout') IS NULL ORDER BY created_at DESC"
.venv/Scripts/python.exe -m sandbox.runner --db "$TMP/replay-check.db" replay RUN_ID
```

(Use Python's `sqlite3` module if the CLI is missing. Replay reuses the stored replies and makes no model call; the copy keeps the owner's run list clean.) Expected: `status: complete` and the source run's final fingerprint. If no stored live run matches the current code version, record that and rely on the Task 2 and Task 4 tests.

- [x] **Step 6: Write the record**

- `docs/town2-runs.md`: add "Layout" (the `ROWS` picture in a code block, street and named-place list, place counts by kind, `TOWN2_FINGERPRINT`), "Pinned placements" (stage3, A, B with tiles, (x, y) and rule), "Free checks" (the Step 4 table) and "Old runs" (the Step 5 run ids and fingerprint).
- `docs/stage3-scenario.md`: a new amendment at the top in the style of the 2026-11-06 one: "Amended 2026-11-18, before any E2 run on it: the town2 layout", with the re-pinned table (id, kind, severity, where, ticks), the rules as written in `tests/town2_rules.py`, N traffic-only residents, and Scenario A and B.
- `docs/e2-patterns-preregistration.md`: "## Addendum 5 (2026-11-18, before any E2 run on it): the town2 layout; N traffic-only agents", in the style of Addenda 3 and 4: the town (41 x 31, hand-authored, map seed 1 kinds, fingerprint, roundabouts, curves, cul-de-sac; road closures still straight runs); the population (40 agents plus N traffic-only, chosen by the stated rule, with the before/closure figures); the re-pinned placements (`docs/stage3-scenario.md`); `E2_LAYOUT` and `E2_TRAFFIC` in `data_problems`; street and place names are display data that never enter a prompt; prompt, decision rules and constants unchanged, and no pattern, cell or threshold changes; before E2 on this town the live gate (seeds 1-3), seeds 4 and 5 and the memory-off arm (seeds 1-3) are run on it, each paid run with the owner's go.

- [x] **Step 7: Full check**

Run: `.venv/Scripts/python.exe -m pytest -q && .venv/Scripts/python.exe -m ruff check src tests scripts && .venv/Scripts/python.exe scripts/gen_types.py --check`
Expected: all pass, ruff clean, types up to date.

- [x] **Step 8: Commit on this session's branch**

```bash
git add scripts/town2_checks.py tests/test_town2_checks.py docs/town2-runs.md docs/town2-checks.json docs/stage3-scenario.md docs/e2-patterns-preregistration.md
git commit -m "Record the town2 free checks, re-pinned scenarios and E2 Addendum 5"
```
