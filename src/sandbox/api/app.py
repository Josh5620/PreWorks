"""The HTTP API for the viewer: the map, starting runs, and reading a run's progress, index,
movement frames and agent rows; for Stage 3, the decisions made at a tick, a run's decision
stats and the models a live run can name. Request and response bodies are in `api.schemas`.

Runs execute on a background thread (`api.jobs.RunQueue`) and write to the configured
database (`Settings.database_path`, resolved from the repo root). Every read opens its own
read-only connection and closes it, so reads go on while a run is being written.
"""

import sqlite3
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi import Path as PathParam
from pydantic import BaseModel

from sandbox import __version__
from sandbox.api import jobs
from sandbox.api.schemas import (
    AgentState,
    DecisionEntry,
    FramePositions,
    IndexSeries,
    MapPlace,
    MapView,
    ModelList,
    RunAccepted,
    RunInfo,
    RunRequest,
    RunStats,
)
from sandbox.domain.citymap import MapError
from sandbox.providers.models import CAPABILITIES
from sandbox.runner import readers
from sandbox.runner.db import connect_writer, resolve_db_path
from sandbox.runner.frames import InPlace, OnRoad, Position
from sandbox.runner.run import new_run_id
from sandbox.settings import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]
Tick = Annotated[int, PathParam(ge=0)]
NO_STATS = readers.DecisionStats(0, 0, 0.0, 0, 0, 0, 0.0)  # a run not stored yet


class Health(BaseModel):
    status: str
    version: str
    sim_model: str | None
    openrouter_key_set: bool
    gemini_key_set: bool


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


def _info(summary: readers.RunSummary) -> RunInfo:
    return RunInfo(
        run_id=summary.run_id,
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


def _entry(d: readers.TickDecision, zone: int) -> DecisionEntry:
    return DecisionEntry(
        agent_id=d.agent_id,
        zone=zone,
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


def create_app() -> FastAPI:
    queue = jobs.RunQueue()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Create the database and its schema before serving, so a reader never meets a file
        # the first run's writer has created but not yet given a schema.
        settings = app.dependency_overrides.get(get_settings, get_settings)()
        connect_writer(_db_path(settings)).close()
        yield
        queue.shutdown()

    app = FastAPI(title="Agent Sandbox API", version=__version__, lifespan=lifespan)
    app.state.runs = queue

    def find_run(conn: sqlite3.Connection | None, run_id: str) -> RunInfo:
        """The run from the database, or from the queue if not stored yet; else 404. The
        queue is asked first: a run leaves it only after its row is stored."""
        job = queue.job(run_id)
        summary = None if conn is None else readers.run_summary(conn, run_id)
        if summary is not None:
            return _info(summary)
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
            gemini_key_set=settings.gemini_api_key is not None,
        )

    @app.get("/api/map", response_model=MapView)
    def get_map(seed: Annotated[int, Query(ge=0)] = 1) -> MapView:
        try:
            city = jobs.city_for(seed)
        except MapError as e:
            raise HTTPException(400, f"setup: {e}") from e
        return MapView(
            width=city.width,
            height=city.height,
            tiles=[int(t) for t in city.tiles],
            zones=list(city.zones),
            places=[
                MapPlace(
                    place_id=p.place_id,
                    kind=p.kind.value,
                    building=p.building,
                    entrances=list(p.entrances),
                    zone=p.zone,
                )
                for p in city.places
            ],
        )

    @app.get("/api/models", response_model=ModelList)
    def list_models(settings: SettingsDep) -> ModelList:
        default = jobs.default_model(settings)
        return ModelList(
            default_model=default,
            models=list(dict.fromkeys([default, *sorted(CAPABILITIES)])),
            live_key_set=jobs.live_key_set(settings),
            spend_cap_usd=settings.spend_cap_usd,
        )

    @app.post("/api/runs", response_model=RunAccepted, status_code=202)
    def create_run(body: RunRequest, settings: SettingsDep) -> RunAccepted:
        try:
            config = jobs.check_request(body, settings)
        except jobs.RequestError as e:
            raise HTTPException(400, str(e)) from e
        job = queue.submit(_db_path(settings), new_run_id(), config, settings)
        return RunAccepted(run_id=job.run_id, status=job.status)

    @app.get("/api/runs", response_model=list[RunInfo])
    def list_runs(settings: SettingsDep) -> list[RunInfo]:
        queued = queue.jobs()
        with _reader(settings) as conn:
            stored = [] if conn is None else readers.list_runs(conn, newest_first=True)
            out = [_job_info(j) for j in queued if j.run_id not in stored]
            for run_id in stored:
                summary = readers.run_summary(conn, run_id)
                if summary is not None:
                    out.append(_info(summary))
        return out

    @app.get("/api/runs/{run_id}", response_model=RunInfo)
    def get_run(run_id: str, settings: SettingsDep) -> RunInfo:
        with _reader(settings) as conn:
            return find_run(conn, run_id)

    @app.get("/api/runs/{run_id}/index", response_model=IndexSeries)
    def get_index(run_id: str, settings: SettingsDep) -> IndexSeries:
        with _reader(settings) as conn:
            find_run(conn, run_id)
            table = {} if conn is None else readers.index_table(conn, run_id)
        series = {
            scope: [(p.tick, p.value) for p in table.get(scope, [])] for scope in readers.SCOPES
        }
        return IndexSeries(**series)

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
            zones = [] if conn is None else readers.agent_zones(conn, run_id)
        if not rows:
            raise HTTPException(404, f"no agent rows for run {run_id} at tick {tick}")
        return [
            AgentState(
                agent_id=r.agent_id,
                place_id=r.place_id,
                burden=r.burden,
                zone=zones[r.agent_id],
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
            zones = readers.agent_zones(conn, run_id) if calls else []
        return [_entry(d, zones[d.agent_id]) for d in calls]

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

    return app


app = create_app()
