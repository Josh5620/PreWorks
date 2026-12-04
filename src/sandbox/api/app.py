"""The HTTP API for the viewer: the map, starting runs, and reading a run's progress, index,
movement frames and agent rows; for Stage 3, the decisions made at a tick, a run's decision
stats and the models a live run can name; for Stage 4, stopping and naming a run, one
resident across a run, comparing runs and exporting one. Bodies are in `api.schemas`.

Runs execute on a background thread (`api.jobs.RunQueue`) and write to the configured
database (`Settings.database_path`, resolved from the repo root). Every read opens its own
read-only connection and closes it, so reads go on while a run is being written.
"""

import json
import logging
import re
import sqlite3
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, closing, contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi import Path as PathParam
from pydantic import BaseModel

from sandbox import __version__
from sandbox.api import jobs
from sandbox.api.schemas import (
    AgentState,
    CompareAnalysis,
    ComparedRun,
    CompareRating,
    CompareReport,
    CompareResult,
    CompareRun,
    DecisionEntry,
    FramePositions,
    IndexSeries,
    IndexSummaries,
    Layout,
    MapPlace,
    MapPreviewRequest,
    MapStreet,
    MapView,
    ModelList,
    ReportAnalysis,
    ReportDisruption,
    ReportQuote,
    ReportRating,
    ReportStreet,
    ResidentDecision,
    ResidentDetail,
    ResidentMemory,
    ResidentTrait,
    RunAccepted,
    RunInfo,
    RunRename,
    RunReport,
    RunRequest,
    RunStats,
    ScopeSummary,
)
from sandbox.domain import town_plans
from sandbox.domain.citymap import (
    GRID_BLOCK,
    GRID_HEIGHT,
    GRID_WIDTH,
    TOWN2_HEIGHT,
    TOWN2_WIDTH,
    TOWN_LAYOUT,
    CityMap,
    MapError,
)
from sandbox.domain.persona import TRAITS, decode
from sandbox.domain.town2 import PLACE_TILES, STATED_KINDS, STREET_TILES, STREETS
from sandbox.providers.errors import ProviderError
from sandbox.providers.models import MODEL_CHOICES, MODEL_LABELS
from sandbox.providers.openrouter import ClientConfig, OpenRouterProvider
from sandbox.runner import db, export, readers, report
from sandbox.runner.db import (
    connect_writer,
    resolve_db_path,
    save_compare_report,
    save_report,
    set_run_name,
    stop_interrupted_runs,
)
from sandbox.runner.frames import InPlace, OnRoad, Position
from sandbox.runner.run import new_run_id
from sandbox.settings import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]
Tick = Annotated[int, PathParam(ge=0)]
NO_STATS = readers.DecisionStats(0, 0, 0.0, 0, 0, 0, 0.0)  # a run not stored yet
ACTIVE_STATUSES = ("pending", "running")


def _street_tiles(layout: str | None) -> dict[int, str]:
    """Road tile to street name on a street plan; none on the grid town."""
    if layout == "town2":
        return STREET_TILES
    return town_plans.street_tiles(layout) if layout in town_plans.PLANS else {}


def _street_views(layout: str) -> list[MapStreet]:
    # streets in letter order, as town2 always listed them
    letters = STREETS if layout == "town2" else town_plans.NAMES
    roads: dict[str, list[int]] = {name: [] for name in letters.values()}
    for tile, name in _street_tiles(layout).items():
        roads[name].append(tile)
    return [MapStreet(name=k, tiles=v) for k, v in roads.items() if v]


def _map_view(city: CityMap, layout: str, block: int | None) -> MapView:
    names = PLACE_TILES if layout == "town2" else {}
    stated = {y * city.width + x: k for (x, y), k in STATED_KINDS.items()}
    streets = [
        MapStreet(name=s.name, tiles=[t for t in s.tiles if t in city.roads])
        for s in (_street_views(layout) if layout != "grid" else [])
    ]
    return MapView(
        width=city.width,
        height=city.height,
        block=block,
        tiles=[int(t) for t in city.tiles],
        places=[
            MapPlace(
                place_id=p.place_id,
                kind=p.kind.value,
                building=p.building,
                entrances=list(p.entrances),
                # an edited place that changed kind loses its stated name
                name=names.get(p.building) if stated.get(p.building) == p.kind.value else None,
            )
            for p in city.places
        ],
        streets=[s for s in streets if s.tiles] if layout != "grid" else None,
    )


MAX_COMPARED = 6
MAX_REPORTED = 4  # runs in one comparison report


class Health(BaseModel):
    status: str
    version: str
    sim_model: str | None
    openrouter_key_set: bool
    respondents: str


def _db_path(settings: Settings) -> Path:
    return resolve_db_path(settings.database_path)


@contextmanager
def _reader(settings: Settings) -> Iterator[sqlite3.Connection | None]:
    """A read-only snapshot of the database (always closed), or None before any run has
    created the file."""
    path = _db_path(settings)
    if not path.is_file():
        yield None
        return
    with readers.open_reader(path) as conn, readers.snapshot(conn):
        yield conn


def _info(summary: readers.RunSummary, name: str | None = None) -> RunInfo:
    return RunInfo(
        run_id=summary.run_id,
        name=name,
        status=summary.status,
        ticks_done=summary.ticks_done,
        n_ticks=summary.n_ticks,
        failure_reason=summary.failure_reason,
        created_at=summary.created_at,
        config=summary.config,
        decider=summary.decider,
        model=summary.model,
        invalid=summary.invalid,
    )


def _job_info(job: jobs.Job) -> RunInfo:
    decision = job.config.get("decision") or {}
    return RunInfo(
        run_id=job.run_id,
        name=job.name,
        status=job.status,
        ticks_done=0,
        n_ticks=job.n_ticks,
        failure_reason=job.failure_reason,
        created_at=None,
        config=job.config,
        decider=decision.get("decider", "none"),
        model=decision.get("model"),
        invalid=False,
    )


def _entry(d: readers.TickDecision) -> DecisionEntry:
    return DecisionEntry(
        agent_id=d.agent_id,
        call_kind=d.call_kind,
        trigger_kind=d.trigger_kind,
        origin_tick=d.origin_tick,
        action=d.action,
        target=d.target,
        utterance=d.utterance,
        rationale=d.rationale,
        upset_raw=d.delta_raw,
        upset_applied=d.delta_clamped,
        charged=d.delta_charged,
        burden_channel=d.burden_channel,
        attempt=d.attempt,
        attempts=d.attempts,
        outcome=d.outcome,
        failure_reason=d.failure_reason,
        earlier_failures=list(d.earlier_failures),
        injected=d.injected,
    )


def _position(p: Position) -> int:
    match p:
        case OnRoad(tile=tile):
            return tile
        case InPlace(place_id=place_id):
            return -1 - place_id
    raise TypeError(f"not a position: {p!r}")


def _town_names(layout: str | None) -> tuple[dict[int, str], dict[int, str]]:
    """The report's display names: road tile to street, building tile to place name (only
    town2 names its places)."""
    return _street_tiles(layout), PLACE_TILES if layout == "town2" else {}


NO_AI_NOTE = (
    "This run was decided without AI, so its residents gave no reasons of their own and"
    " there is no written analysis. Run the same setup with an AI model to get one. The"
    " figures here are counted from the run itself."
)
NO_KEY_NOTE = (
    "The written analysis needs an OpenRouter key: add OPENROUTER_API_KEY to .env and"
    " restart the server. The figures here are counted from the run itself."
)


COMPARE_NO_AI_NOTE = (
    "At least one of these runs was decided without AI, so its residents gave no reasons of"
    " their own and there is no written comparison. Compare runs made with an AI model to get"
    " one. The figures here are counted from the runs themselves."
)


def _compare_analysis(stored: readers.StoredReport) -> CompareAnalysis:
    data = json.loads(stored.analysis_json)
    return CompareAnalysis(
        headline=data["headline"],
        what_differed=data["what_differed"],
        suggestions=data["suggestions"],
        ratings=[CompareRating(**r) for r in data["ratings"]],
        model=stored.model,
        created_at=stored.created_at,
    )


def _analysis(stored: readers.StoredReport) -> ReportAnalysis:
    data = json.loads(stored.analysis_json)
    return ReportAnalysis(
        headline=data["headline"],
        summary=data["summary"],
        suggestions=data["suggestions"],
        feasibility=[ReportRating(**r) for r in data["feasibility"]],
        model=stored.model,
        created_at=stored.created_at,
    )


def _quote(q: report.QuoteFact) -> ReportQuote:
    return ReportQuote(agent_id=q.agent_id, street=q.street, tick=q.tick, text=q.text)


def _report_body(
    run_id: str,
    facts: report.RunFacts,
    stored: readers.StoredReport | None,
    state: str,
    note: str | None = None,
) -> RunReport:
    """The report as served; a kept analysis makes it ready, whatever `state` says."""
    return RunReport(
        run_id=run_id,
        residents=facts.residents,
        mean_index=facts.mean_index,
        hit_index=facts.hit_index,
        hit_residents=facts.hit_residents,
        everyday_index=facts.everyday_index,
        peak_index=facts.peak_index,
        peak_tick=facts.peak_tick,
        upset_at_peak=facts.upset_at_peak,
        lost_disrupted=facts.lost_disrupted,
        lost_undisrupted=facts.lost_undisrupted,
        disrupted_days=facts.disrupted_days,
        undisrupted_days=facts.undisrupted_days,
        streets=[
            ReportStreet(
                name=s.name, residents=s.residents, upset=s.upset, quote=s.quote and _quote(s.quote)
            )
            for s in facts.streets
        ],
        upset_further=facts.upset_further,
        disruptions=[ReportDisruption(**asdict(d)) for d in facts.disruptions],
        quotes=[_quote(q) for q in facts.quotes],
        analysis=None if stored is None else _analysis(stored),
        analysis_state="ready" if stored is not None else state,
        note=None if stored is not None else note,
    )


def create_app() -> FastAPI:
    queue = jobs.RunQueue()
    report_lock = threading.Lock()  # one analysis call at a time, so a double click pays once

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Create the database and its schema before serving, so a reader never meets a file
        # the first run's writer has created but not yet given a schema.
        settings = app.dependency_overrides.get(get_settings, get_settings)()
        with closing(connect_writer(_db_path(settings))) as conn:
            stop_interrupted_runs(conn)
        yield
        queue.shutdown()

    app = FastAPI(title="Agent Sandbox API", version=__version__, lifespan=lifespan)
    app.state.runs = queue
    app.state.report_transport = None  # tests put an httpx.MockTransport here: no network

    def find_run(conn: sqlite3.Connection | None, run_id: str) -> RunInfo:
        """The run from the database, or from the queue if not stored yet; else 404. The
        queue is asked first: a run leaves it only after its row is stored."""
        job = queue.job(run_id)
        summary = None if conn is None else readers.run_summary(conn, run_id)
        if summary is not None:
            name = job.name if job is not None else readers.run_names(conn).get(run_id)
            return _info(summary, name)
        if job is not None:
            return _job_info(job)
        raise HTTPException(404, f"no run {run_id}")

    @app.get("/api/health", response_model=Health)
    def health() -> Health:
        settings = get_settings()
        return Health(
            status="ok",
            version=__version__,
            sim_model=settings.sim_model,
            openrouter_key_set=settings.openrouter_api_key is not None,
            respondents=settings.respondents,
        )

    @app.get("/api/map", response_model=MapView, response_model_exclude_none=True)
    def get_map(
        seed: Annotated[int, Query(ge=0)] = 1,
        width: Annotated[int | None, Query(ge=11, le=101)] = None,
        height: Annotated[int | None, Query(ge=11, le=101)] = None,
        block: Annotated[int | None, Query(ge=3, le=50)] = None,
        layout: Layout = TOWN_LAYOUT,
    ) -> MapView:
        town = layout != "grid"
        if town:
            width, height = width or TOWN2_WIDTH, height or TOWN2_HEIGHT
        else:
            width, height, block = width or GRID_WIDTH, height or GRID_HEIGHT, block or GRID_BLOCK
        try:
            city = jobs.city_for(layout, seed, width, height, block)
        except MapError as e:
            raise HTTPException(400, f"setup: {e}") from e
        return _map_view(city, layout, None if town else block)

    @app.post("/api/map/preview", response_model=MapView, response_model_exclude_none=True)
    def preview_map(body: MapPreviewRequest) -> MapView:
        """The street plan with hand edits applied, or a 400 with the plain reason."""
        edits = tuple((e.tile, e.kind) for e in body.edits)
        if body.layout == "grid":
            raise HTTPException(400, "setup: the old grid town cannot be edited")
        try:
            city = jobs.city_for(body.layout, body.seed, TOWN2_WIDTH, TOWN2_HEIGHT, None, edits)
        except MapError as e:
            raise HTTPException(400, f"setup: {e}") from e
        return _map_view(city, body.layout, None)

    @app.get("/api/models", response_model=ModelList)
    def list_models(settings: SettingsDep) -> ModelList:
        default = jobs.default_model(settings)
        return ModelList(
            default_model=default,
            models=list(MODEL_CHOICES),
            model_labels=[MODEL_LABELS[m] for m in MODEL_CHOICES],
            live_key_set=jobs.live_key_set(settings),
            spend_cap_usd=settings.spend_cap_usd,
            default_traffic=RunRequest.model_fields["traffic"].default,
        )

    @app.post("/api/runs", response_model=RunAccepted, status_code=202)
    def create_run(body: RunRequest, settings: SettingsDep) -> RunAccepted:
        try:
            config = jobs.check_request(body, settings)
        except jobs.RequestError as e:
            raise HTTPException(400, str(e)) from e
        job = queue.submit(_db_path(settings), new_run_id(), config, settings, body.name)
        return RunAccepted(run_id=job.run_id, status=job.status)

    @app.get("/api/runs", response_model=list[RunInfo])
    def list_runs(settings: SettingsDep) -> list[RunInfo]:
        queued = queue.jobs()
        with _reader(settings) as conn:
            stored = [] if conn is None else readers.list_runs(conn, newest_first=True)
            names = {} if conn is None else readers.run_names(conn)
            names |= {j.run_id: j.name for j in queued}
            out = [_job_info(j) for j in queued if j.run_id not in stored]
            for run_id in stored:
                summary = readers.run_summary(conn, run_id)
                if summary is not None:
                    out.append(_info(summary, names.get(run_id)))
        return out

    @app.get("/api/runs/{run_id}", response_model=RunInfo)
    def get_run(run_id: str, settings: SettingsDep) -> RunInfo:
        with _reader(settings) as conn:
            return find_run(conn, run_id)

    @app.patch("/api/runs/{run_id}", response_model=RunInfo)
    def rename_run(run_id: str, body: RunRename, settings: SettingsDep) -> RunInfo:
        with _reader(settings) as conn:
            find_run(conn, run_id)
        if not queue.rename(run_id, body.name):
            with closing(connect_writer(_db_path(settings))) as writer:
                set_run_name(writer, run_id, body.name)
        with _reader(settings) as conn:
            return find_run(conn, run_id)

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete_run(run_id: str, settings: SettingsDep) -> None:
        """Remove a finished, stopped or failed run for good; a live one must be stopped first."""
        with _reader(settings) as conn:
            info = find_run(conn, run_id)
        if info.status in ACTIVE_STATUSES:
            raise HTTPException(409, f"run {run_id} is {info.status}; stop it before deleting")
        with closing(connect_writer(_db_path(settings))) as writer:
            db.delete_run(writer, run_id)

    @app.post("/api/runs/{run_id}/stop", response_model=RunInfo, status_code=202)
    def stop_run(run_id: str, settings: SettingsDep) -> RunInfo:
        """Ask a run to stop after its current tick; it is then listed as stopped."""
        with _reader(settings) as conn:
            info = find_run(conn, run_id)
            if not queue.stop(run_id):
                raise HTTPException(409, f"run {run_id} is {info.status}, not running here")
            return info

    @app.get("/api/runs/{run_id}/index", response_model=IndexSeries)
    def get_index(run_id: str, settings: SettingsDep) -> IndexSeries:
        with _reader(settings) as conn:
            find_run(conn, run_id)
            series = [] if conn is None else readers.index_series(conn, run_id)
        return IndexSeries(all=[(p.tick, p.value) for p in series])

    @app.get("/api/runs/{run_id}/frames/{tick}", response_model=FramePositions)
    def get_frame(run_id: str, tick: Tick, settings: SettingsDep) -> FramePositions:
        with _reader(settings) as conn:
            frame = None if conn is None else readers.frames_for_tick(conn, run_id, tick)
        if frame is None:
            raise HTTPException(404, f"no frame for run {run_id} at tick {tick}")
        return FramePositions(tick=tick, steps=[[_position(p) for p in row] for row in frame])

    @app.get("/api/runs/{run_id}/agents/{tick}", response_model=list[AgentState])
    def get_agents(run_id: str, tick: Tick, settings: SettingsDep) -> list[AgentState]:
        with _reader(settings) as conn:
            rows = [] if conn is None else readers.agent_rows(conn, run_id, tick)
        if not rows:
            raise HTTPException(404, f"no agent rows for run {run_id} at tick {tick}")
        return [
            AgentState(
                agent_id=r.agent_id,
                place_id=r.place_id,
                burden=r.burden,
                lost=r.lost,
                travelled=r.travelled,
            )
            for r in rows
        ]

    @app.get("/api/runs/{run_id}/decisions/{tick}", response_model=list[DecisionEntry])
    def get_decisions(run_id: str, tick: Tick, settings: SettingsDep) -> list[DecisionEntry]:
        with _reader(settings) as conn:
            find_run(conn, run_id)
            if conn is None:
                return []
            calls = readers.tick_decisions(conn, run_id, tick)
        return [_entry(d) for d in calls]

    @app.get("/api/runs/{run_id}/residents/{agent_id}", response_model=ResidentDetail)
    def get_resident(run_id: str, agent_id: Tick, settings: SettingsDep) -> ResidentDetail:
        with _reader(settings) as conn:
            profile = None if conn is None else readers.agent_profile(conn, run_id, agent_id)
            if profile is None:
                raise HTTPException(404, f"run {run_id} has no resident {agent_id}")
            burden = readers.agent_burden(conn, run_id, agent_id)
            calls = readers.agent_decisions(conn, run_id, agent_id)
            memories = readers.agent_memories(conn, run_id, agent_id)
        persona = decode(profile.code)
        return ResidentDetail(
            agent_id=agent_id,
            traits=[
                ResidentTrait(name=t.name, value=persona.label(t.key))
                for t in TRAITS
                if t.key != "zone"
            ],
            burden=burden,
            decisions=[ResidentDecision(tick=tick, decision=_entry(d)) for tick, d in calls],
            memories=[
                ResidentMemory(memory_id=m.memory_id, tick=m.tick, kind=m.kind, content=m.content)
                for m in memories
            ],
        )

    @app.get("/api/runs/{run_id}/export")
    def export_run(run_id: str, settings: SettingsDep) -> Response:
        """The run's data as a zip of CSV files and its configuration."""
        with _reader(settings) as conn:
            info = find_run(conn, run_id)
            if info.status in ACTIVE_STATUSES or conn is None:
                raise HTTPException(409, f"run {run_id} is {info.status}; export it when it ends")
            summary = readers.run_summary(conn, run_id)
            if summary is None:
                raise HTTPException(409, f"run {run_id} never started, so it has no data")
            body = export.run_zip(conn, summary, info.name)
        stem = re.sub(r"[^A-Za-z0-9_-]+", "-", info.name or run_id).strip("-") or run_id
        return Response(
            body,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{stem}.zip"'},
        )

    @app.get("/api/compare", response_model=CompareResult)
    def compare_runs(
        settings: SettingsDep, runs: Annotated[list[str], Query(min_length=2)]
    ) -> CompareResult:
        """Two or more finished runs. A run cut short or marked invalid (D7) is refused: it
        would be compared over different ticks, or on too few decisions."""
        if len(set(runs)) != len(runs):
            raise HTTPException(400, "a run is listed twice")
        if len(runs) > MAX_COMPARED:
            raise HTTPException(400, f"compare at most {MAX_COMPARED} runs at a time")
        out = []
        with _reader(settings) as conn:
            for run_id in runs:
                info = find_run(conn, run_id)
                if info.status != "complete":
                    raise HTTPException(400, f"run {run_id} is {info.status}, not complete")
                if info.invalid:
                    raise HTTPException(400, f"run {run_id} is invalid: too many lost decisions")
                series = readers.index_series(conn, run_id)
                hit, _, _ = report.hit_facts(conn, readers.run_summary(conn, run_id))
                out.append(
                    CompareRun(
                        run=info,
                        index=IndexSeries(all=[(p.tick, p.value) for p in series]),
                        summary=IndexSummaries(
                            all=ScopeSummary(**asdict(readers.summarise_index(series)))
                        ),
                        hit_index=hit,
                    )
                )
        return CompareResult(runs=out)

    @app.get("/api/runs/{run_id}/stats", response_model=RunStats)
    def get_stats(run_id: str, settings: SettingsDep) -> RunStats:
        with _reader(settings) as conn:
            info = find_run(conn, run_id)
            summary = None if conn is None else readers.run_summary(conn, run_id)
            stats = NO_STATS if summary is None else readers.decision_stats(conn, run_id)
        flags = (summary.flags if summary is not None else None) or {}
        return RunStats(
            run_id=run_id,
            decider=info.decider,
            model=info.model,
            invalid=info.invalid,
            output_fallback=bool(flags.get("output_fallback", False)),
            **asdict(stats),
        )

    def report_facts(
        run_id: str, settings: Settings
    ) -> tuple[RunInfo, report.RunFacts, readers.StoredReport | None]:
        with _reader(settings) as conn:
            info = find_run(conn, run_id)
            summary = None if conn is None else readers.run_summary(conn, run_id)
            if info.status != "complete" or summary is None:
                raise HTTPException(
                    409, f"run {run_id} is {info.status}; reports are for finished runs"
                )
            names = _town_names((summary.config.get("map") or {}).get("layout"))
            facts = report.run_facts(conn, summary, *names)
            return info, facts, readers.stored_report(conn, run_id)

    # shortcut: failures are kept in memory, so a server restart allows one more automatic try; store them in the database if that ever matters  # noqa: E501
    writing: set[str] = set()  # runs and comparisons whose analysis is being written now
    failed_notes: dict[str, str] = {}  # runs and comparisons whose last write failed

    def report_state(info: RunInfo, settings: Settings) -> tuple[str, str | None]:
        if info.run_id in writing:
            return "writing", None
        note = failed_notes.get(info.run_id)
        if note is not None:
            return "failed", note
        return base_report_state(info, settings)

    def base_report_state(info: RunInfo, settings: Settings) -> tuple[str, str | None]:
        if info.decider != "live" or not info.model:
            return "no_ai", NO_AI_NOTE
        if not jobs.live_key_set(settings):
            return "no_key", NO_KEY_NOTE
        return "can_write", None

    @app.get("/api/runs/{run_id}/report", response_model=RunReport)
    def get_report(run_id: str, settings: SettingsDep) -> RunReport:
        """A finished run's facts, with its written analysis if one was made. No AI call."""
        info, facts, stored = report_facts(run_id, settings)
        return _report_body(run_id, facts, stored, *report_state(info, settings))

    def make_report(run_id: str, settings: Settings, retry: bool = False) -> RunReport:
        """Write the analysis with one call to the run's own model, keep it and return the
        report. A kept analysis comes back as it is, with no call. A run without AI, a
        missing key or a failed call returns the facts with a note, and nothing is kept."""
        writing.add(run_id)  # before the lock, so a waiting request already reads "writing"
        try:
            with report_lock:
                return _make_report(run_id, settings, retry)
        finally:
            writing.discard(run_id)

    def _make_report(run_id: str, settings: Settings, retry: bool) -> RunReport:
        info, facts, stored = report_facts(run_id, settings)
        state, note = base_report_state(info, settings)
        if stored is not None or state != "can_write":
            return _report_body(run_id, facts, stored, state, note)
        failed = failed_notes.get(run_id)
        if failed is not None and not retry:
            return _report_body(run_id, facts, None, "failed", failed)
        key = settings.openrouter_api_key
        assert key is not None and info.model is not None
        failed_notes.pop(run_id, None)
        try:
            with OpenRouterProvider(
                key.get_secret_value(),
                info.model,
                config=ClientConfig.from_settings(settings),
                transport=app.state.report_transport,
            ) as provider:
                analysis, cost = report.write_analysis(
                    facts,
                    lambda messages, name, schema: provider.complete_json(
                        messages,
                        name,
                        schema,
                        max_tokens=report.ANALYSIS_MAX_TOKENS,
                        temperature=report.ANALYSIS_TEMPERATURE,
                    ),
                )
        except (ProviderError, report.AnalysisError) as e:
            why = f"The written analysis could not be made ({e}). Nothing was kept; try again."
            failed_notes[run_id] = why
            return _report_body(run_id, facts, None, "failed", why)
        with closing(connect_writer(_db_path(settings))) as writer:
            save_report(writer, run_id, info.model, analysis.model_dump_json(), cost)
        with _reader(settings) as conn:
            stored = readers.stored_report(conn, run_id)
        return _report_body(run_id, facts, stored, "ready")

    @app.post("/api/runs/{run_id}/report/analysis", response_model=RunReport)
    def write_report(run_id: str, settings: SettingsDep, retry: bool = False) -> RunReport:
        """Write the analysis now (see `make_report`); also done on its own when a live run
        finishes."""
        return make_report(run_id, settings, retry)

    def auto_write(run_id: str, settings: Settings) -> None:
        """Called by the queue when a run has finished: a live run's analysis is written
        without being asked. Failure is kept as the report's failed state."""
        try:
            make_report(run_id, settings)
        except HTTPException:  # the run did not finish: nothing to write
            pass
        except Exception:
            logging.getLogger(__name__).exception("analysis for %s failed", run_id)
            failed_notes[run_id] = "The written analysis could not be made. Try again."

    queue.on_complete = auto_write

    def compare_facts(
        runs: str, settings: Settings
    ) -> tuple[str, list[tuple[RunInfo, report.RunFacts, ComparedRun]], list[str]]:
        """The sorted key, each run's info, facts and served body, and the counted reasons;
        400 unless 2 to 4 distinct finished, valid runs."""
        ids = [r.strip() for r in runs.split(",") if r.strip()]
        if not 2 <= len(ids) <= MAX_REPORTED:
            raise HTTPException(400, f"a comparison report takes 2 to {MAX_REPORTED} runs")
        if len(set(ids)) != len(ids):
            raise HTTPException(400, "a run is listed twice")
        out = []
        for run_id in ids:
            info, facts, stored = report_facts(run_id, settings)
            if info.invalid:
                raise HTTPException(400, f"run {run_id} is invalid: too many lost decisions")
            with _reader(settings) as conn:
                series = readers.index_series(conn, run_id)
            body = ComparedRun(
                run=info,
                index=IndexSeries(all=[(p.tick, p.value) for p in series]),
                summary=IndexSummaries(all=ScopeSummary(**asdict(readers.summarise_index(series)))),
                report=_report_body(run_id, facts, stored, *report_state(info, settings)),
                upset_ever=facts.upset_ever,
            )
            out.append((info, facts, body))
        reasons = report.compare_reasons([(i.name or i.run_id, f) for i, f, _ in out])
        return ",".join(sorted(ids)), out, reasons

    def compare_state(infos: list[RunInfo], settings: Settings) -> tuple[str, str | None]:
        if any(i.decider != "live" or not i.model for i in infos):
            return "no_ai", COMPARE_NO_AI_NOTE
        if not jobs.live_key_set(settings):
            return "no_key", NO_KEY_NOTE
        return "can_write", None

    def compare_body(
        key: str, out: list, reasons: list[str], state: str, note: str | None, settings: Settings
    ) -> CompareReport:
        with _reader(settings) as conn:
            stored = readers.stored_compare_report(conn, key)
        return CompareReport(
            runs=[body for _, _, body in out],
            reasons=reasons,
            analysis=None if stored is None else _compare_analysis(stored),
            analysis_state="ready" if stored is not None else state,
            note=None if stored is not None else note,
        )

    @app.get("/api/compare/report", response_model=CompareReport)
    def get_compare_report(runs: str, settings: SettingsDep) -> CompareReport:
        """2 to 4 finished runs' facts side by side (`runs=a,b`), with the written comparison
        if one was made. No AI call."""
        key, out, reasons = compare_facts(runs, settings)
        state, note = compare_state([i for i, _, _ in out], settings)
        if state == "can_write":
            if key in writing:
                state = "writing"
            elif (failed := failed_notes.get(key)) is not None:
                state, note = "failed", failed
        return compare_body(key, out, reasons, state, note, settings)

    @app.post("/api/compare/report/analysis", response_model=CompareReport)
    def write_compare_report(
        runs: str, settings: SettingsDep, retry: bool = False
    ) -> CompareReport:
        """Write the comparison with one call to the first run's model, keep it under the
        sorted run ids and return the report; a kept one comes back with no call. Runs
        without AI, a missing key or a failed call return the facts with a note; a failed
        write is not tried again until `retry` is set."""
        # the key is what compare_facts returns; it validates the ids, so only mark good ones
        marked = ",".join(sorted(r.strip() for r in runs.split(",") if r.strip()))
        writing.add(marked)
        try:
            with report_lock:
                return _make_compare(runs, settings, retry)
        finally:
            writing.discard(marked)

    def _make_compare(runs: str, settings: Settings, retry: bool) -> CompareReport:
        key, out, reasons = compare_facts(runs, settings)
        infos = [i for i, _, _ in out]
        state, note = compare_state(infos, settings)
        served = compare_body(key, out, reasons, state, note, settings)
        if served.analysis is not None or state != "can_write":
            return served
        failed = failed_notes.get(key)
        if failed is not None and not retry:
            return compare_body(key, out, reasons, "failed", failed, settings)
        api_key, model = settings.openrouter_api_key, infos[0].model
        assert api_key is not None and model is not None
        failed_notes.pop(key, None)
        plans = [(i.run_id, i.name or i.run_id, f) for i, f, _ in out]
        try:
            with OpenRouterProvider(
                api_key.get_secret_value(),
                model,
                config=ClientConfig.from_settings(settings),
                transport=app.state.report_transport,
            ) as provider:
                analysis, cost = report.write_comparison(
                    plans,
                    reasons,
                    lambda messages, name, schema: provider.complete_json(
                        messages,
                        name,
                        schema,
                        max_tokens=report.COMPARE_MAX_TOKENS,
                        temperature=report.ANALYSIS_TEMPERATURE,
                    ),
                )
        except (ProviderError, report.AnalysisError) as e:
            why = f"The written comparison could not be made ({e}). Nothing was kept; try again."
            failed_notes[key] = why
            return compare_body(key, out, reasons, "failed", why, settings)
        with closing(connect_writer(_db_path(settings))) as writer:
            save_compare_report(writer, key, model, analysis.model_dump_json(), cost)
        return compare_body(key, out, reasons, "ready", None, settings)

    return app


app = create_app()
