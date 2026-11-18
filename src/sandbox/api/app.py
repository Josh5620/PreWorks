"""The HTTP API for the viewer: the map, starting runs, and reading a run's progress, index,
movement frames and agent rows; for Stage 3, the decisions made at a tick, a run's decision
stats and the models a live run can name; for Stage 4, stopping and naming a run, one
resident across a run, comparing runs and exporting one. Bodies are in `api.schemas`.

Runs execute on a background thread (`api.jobs.RunQueue`) and write to the configured
database (`Settings.database_path`, resolved from the repo root). Every read opens its own
read-only connection and closes it, so reads go on while a run is being written.
"""

import re
import sqlite3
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
    CompareResult,
    CompareRun,
    DecisionEntry,
    FramePositions,
    IndexSeries,
    IndexSummaries,
    Layout,
    MapPlace,
    MapStreet,
    MapView,
    ModelList,
    ResidentDecision,
    ResidentDetail,
    ResidentMemory,
    ResidentTrait,
    RunAccepted,
    RunInfo,
    RunRename,
    RunRequest,
    RunStats,
    ScopeSummary,
)
from sandbox.domain.citymap import (
    GRID_BLOCK,
    GRID_HEIGHT,
    GRID_WIDTH,
    TOWN2_HEIGHT,
    TOWN2_WIDTH,
    TOWN_LAYOUT,
    MapError,
)
from sandbox.domain.persona import TRAITS, decode
from sandbox.domain.town2 import PLACE_NAMES, ROWS, STREETS
from sandbox.providers.models import CAPABILITIES
from sandbox.runner import export, readers
from sandbox.runner.db import (
    connect_writer,
    resolve_db_path,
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


def _street_views() -> list[MapStreet]:
    roads: dict[str, list[int]] = {ch: [] for ch in STREETS}
    for i, ch in enumerate("".join(ROWS)):
        if ch in roads:
            roads[ch].append(i)
    return [MapStreet(name=STREETS[k], tiles=v) for k, v in roads.items()]
MAX_COMPARED = 6


class Health(BaseModel):
    status: str
    version: str
    sim_model: str | None
    openrouter_key_set: bool
    gemini_key_set: bool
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


def create_app() -> FastAPI:
    queue = jobs.RunQueue()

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
            gemini_key_set=settings.gemini_api_key is not None,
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
        town = layout == "town2"
        if town:
            width, height = width or TOWN2_WIDTH, height or TOWN2_HEIGHT
        else:
            width, height, block = width or GRID_WIDTH, height or GRID_HEIGHT, block or GRID_BLOCK
        try:
            city = jobs.city_for(layout, seed, width, height, block)
        except MapError as e:
            raise HTTPException(400, f"setup: {e}") from e
        names = {city.tile(x, y): n for (x, y), (n, _) in PLACE_NAMES.items()} if town else {}
        return MapView(
            width=city.width,
            height=city.height,
            block=None if town else block,
            tiles=[int(t) for t in city.tiles],
            places=[
                MapPlace(
                    place_id=p.place_id,
                    kind=p.kind.value,
                    building=p.building,
                    entrances=list(p.entrances),
                    name=names.get(p.building),
                )
                for p in city.places
            ],
            streets=_street_views() if town else None,
        )

    @app.get("/api/models", response_model=ModelList)
    def list_models(settings: SettingsDep) -> ModelList:
        default = jobs.default_model(settings)
        return ModelList(
            default_model=default,
            models=list(dict.fromkeys([default, *sorted(CAPABILITIES)])),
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
                out.append(
                    CompareRun(
                        run=info,
                        index=IndexSeries(all=[(p.tick, p.value) for p in series]),
                        summary=IndexSummaries(
                            all=ScopeSummary(**asdict(readers.summarise_index(series)))
                        ),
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

    return app


app = create_app()
