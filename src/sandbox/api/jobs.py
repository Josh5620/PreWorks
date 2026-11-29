"""Runs started from the API: checked in the request, then run on a background thread.

`check_request` does the runner's own setup checks (disruption placement, the respondent table)
before anything is stored, so a bad request is refused with nothing created. A live run is
also refused without an OpenRouter key (the message never holds a key) or with a malformed
model id; its model defaults to SIM_MODEL, else the D1 default, and its spend cap to the
configured one (U4). API runs use the respondent table the settings name, synthetic by
default; each run records which one in its configuration.

`RunQueue` runs accepted runs one at a time (a lock serialises them; the database has one
writer) and remembers each run until the runner has stored its row, so a queued run can be
shown before it reaches the database. It passes the API's settings to the runner (the key,
client settings and call log directory of a run with decisions). Stopping one run, or
shutting the queue down, asks the running run to stop after its current tick (status
`stopped`, resumable from the CLI). A run's name waits on its job and is stored once the
runner is done with the database.
"""

import hashlib
import logging
import re
import threading
from contextlib import closing
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from sandbox.api.schemas import RunRequest
from sandbox.domain.citymap import (
    TOWN2_HEIGHT,
    TOWN2_WIDTH,
    CityMap,
    MapError,
    PlaceKind,
    build_map,
)
from sandbox.domain.disruptions import Disruption, DisruptionType, PlacementError
from sandbox.domain.population import sample_population
from sandbox.domain.routine import WORK_RADIUS, distance_to, road_distances
from sandbox.providers.models import MODEL_CHOICES
from sandbox.runner import readers
from sandbox.runner.db import RunStatus, connect_writer, set_run_name
from sandbox.runner.run import (
    DEFAULT_MODEL,
    RunConfig,
    config_dict,
    start_run,
    validate_placements,
)
from sandbox.settings import Settings
from sandbox.tables import REAL_PATH, SYNTHETIC_PATH, load_respondents

logger = logging.getLogger(__name__)
SHUTDOWN_WAIT_S = 10.0
# An OpenRouter model id: "provider/name", optionally with a ":variant" suffix.
MODEL_ID = re.compile(r"[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*(:[a-z0-9._-]+)?", re.I)


class RequestError(ValueError):
    """A run request the runner would refuse. The message starts with the runner's failure
    code: `"placement: ..."`, `"setup: ..."` or `"auth: ..."`."""


@lru_cache(maxsize=16)
def city_for(
    layout: str,
    map_seed: int,
    width: int,
    height: int,
    block: int | None,
    edits: tuple[tuple[int, str], ...] = (),
) -> CityMap:
    """The map a layout, seed, size, road spacing and hand edits name (cached; maps are
    immutable). An edited map must also leave every home a workplace within reach."""
    city = build_map(layout, map_seed, width, height, block, edits)
    if edits:
        _check_reach(city)
    return city


def _check_reach(city: CityMap) -> None:
    works = city.places_of(PlaceKind.WORK)
    for home in city.places_of(PlaceKind.HOME):
        field = road_distances(city, home.entrances)
        if not any(distance_to(field, w) <= WORK_RADIUS for w in works):
            x, y = city.xy(home.building)
            raise MapError(
                f"the home at ({x}, {y}) would have no workplace within {WORK_RADIUS} road tiles"
            )


def default_model(settings: Settings) -> str:
    """The model a live run calls when the request names none."""
    return settings.sim_model or DEFAULT_MODEL


def run_config(body: RunRequest, settings: Settings) -> RunConfig:
    """The runner's configuration for a request; disruption ids follow the list order. A
    live run gets the default model and spend cap when the request gives none."""
    try:
        disruptions = tuple(
            Disruption(
                i,
                DisruptionType(d.kind),
                d.severity,
                d.start_tick,
                d.duration,
                tuple(d.tiles),
                d.place_id,
            )
            for i, d in enumerate(body.disruptions)
        )
    except PlacementError as e:
        raise RequestError(f"placement: {e}") from e
    town = {"map_width": TOWN2_WIDTH, "map_height": TOWN2_HEIGHT}
    if wrong := [k for k, v in town.items() if getattr(body, k) not in (None, v)]:
        raise RequestError(
            f"setup: new runs use the fixed {TOWN2_WIDTH} x {TOWN2_HEIGHT} town; leave out "
            + ", ".join(wrong)
        )
    if body.map_layout == "grid":
        raise RequestError(
            "setup: map_layout grid is the old town, kept for old runs; pick a street plan"
        )
    live = body.decider == "live"
    if body.model is not None and not live:
        raise RequestError("setup: a model is named only for an AI model (live) run")
    if body.model is not None and body.model not in MODEL_CHOICES:
        raise RequestError(f"setup: {body.model!r} is not one of the models offered")
    model = (body.model or default_model(settings)) if live else None
    if model is not None and not MODEL_ID.fullmatch(model):
        raise RequestError(f"setup: {model!r} is not an OpenRouter model id (provider/name)")
    spend_cap = body.spend_cap
    if live and spend_cap is None:
        spend_cap = settings.spend_cap_usd
    try:
        return RunConfig(
            seed=body.seed,
            map_seed=body.map_seed or 1,
            map_layout=body.map_layout,
            map_edits=tuple((e.tile, e.kind) for e in body.map_edits),
            n_agents=body.agents,
            n_traffic=body.traffic,
            n_ticks=body.ticks,
            disruptions=disruptions,
            respondents_path=REAL_PATH if settings.respondents == "real" else SYNTHETIC_PATH,
            distance_rule=body.distance_rule,
            decider=body.decider,
            model=model,
            activation=body.activation,
            memory=body.memory,
            spend_cap=spend_cap,
        )
    except ValueError as e:
        raise RequestError(f"setup: {e}") from e


def live_key_set(settings: Settings) -> bool:
    key = settings.openrouter_api_key
    return key is not None and bool(key.get_secret_value())


def check_request(body: RunRequest, settings: Settings) -> RunConfig:
    """The request as a RunConfig, once its placements and population pass the same checks
    `start_run` makes and a live run has a key. Raises RequestError otherwise; stores
    nothing."""
    if body.decider == "live" and not live_key_set(settings):
        raise RequestError(
            "auth: no OpenRouter key is set; add OPENROUTER_API_KEY to .env and restart the"
            " server to run an AI model"
        )
    config = run_config(body, settings)
    for d in config.disruptions:
        if d.start_tick >= config.n_ticks:
            raise RequestError(
                f"placement: a disruption starts at tick {d.start_tick}, but this run ends at"
                f" tick {config.n_ticks - 1}, so it would never happen. Start it earlier or make"
                " the run longer."
            )
    if not config.respondents_path.is_file():
        raise RequestError(
            f"setup: {config.respondents_path.name} is missing; build it with"
            " scripts/build_respondents.py or set RESPONDENTS=synthetic"
        )
    try:
        city = city_for(
            config.map_layout,
            config.map_seed,
            config.map_width,
            config.map_height,
            config.map_block,
            config.map_edits,
        )
        validate_placements(city, config.disruptions)
    except MapError as e:
        raise RequestError(f"setup: map edits: {e}") from e
    except PlacementError as e:
        raise RequestError(f"placement: {e}") from e
    try:
        respondents = load_respondents(config.respondents_path)
        sample_population(respondents, config.n_agents, config.seed)
    except ValueError as e:
        raise RequestError(f"setup: {e}") from e
    return config


def config_record(config: RunConfig) -> dict[str, Any]:
    """The configuration record `start_run` will store for this config."""
    digest = hashlib.sha256(config.respondents_path.read_bytes()).hexdigest()
    return config_dict(config, digest)


@dataclass
class Job:
    """A run the queue has accepted but the runner has not stored yet (or never will)."""

    run_id: str
    n_ticks: int
    config: dict[str, Any]
    name: str | None = None
    status: RunStatus = "pending"
    failure_reason: str | None = None
    stop: threading.Event = field(default_factory=threading.Event)
    started: bool = False


def _stored(db_path: Path, run_id: str) -> bool:
    try:
        with readers.open_reader(db_path) as conn:
            return readers.run_summary(conn, run_id) is not None
    except FileNotFoundError:
        return False


STOPPED_WAITING = "stopped: stopped before the run started"


class RunQueue:
    def __init__(self) -> None:
        self._run_lock = threading.Lock()
        self._jobs_lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._stopping = threading.Event()
        self.on_complete: Any = None  # called (run_id, settings) when a live run is stored

    def submit(
        self,
        db_path: Path,
        run_id: str,
        config: RunConfig,
        settings: Settings | None = None,
        name: str | None = None,
    ) -> Job:
        """Queue a checked run; returns at once. `settings` (the API's) give a run with
        decisions its key, client settings and call log directory."""
        job = Job(run_id, config.n_ticks, config_record(config), name)
        with self._jobs_lock:
            self._jobs[run_id] = job
        threading.Thread(
            target=self._execute, args=(db_path, job, config, settings), name=run_id, daemon=True
        ).start()
        return job

    def job(self, run_id: str) -> Job | None:
        """The queued run, or None once the runner has stored it (or it was never queued)."""
        with self._jobs_lock:
            return self._jobs.get(run_id)

    def jobs(self) -> list[Job]:
        """Queued runs, newest first."""
        with self._jobs_lock:
            return list(reversed(self._jobs.values()))

    def stop(self, run_id: str) -> bool:
        """Ask one queued or running run to stop; False if the queue no longer holds it."""
        with self._jobs_lock:
            job = self._jobs.get(run_id)
            if job is None or job.status not in ("pending", "running"):
                return False
            job.stop.set()
            if not job.started:
                # Still waiting its turn behind another run, so nothing has to finish first.
                job.status = "stopped"
                job.failure_reason = STOPPED_WAITING
            return True

    def rename(self, run_id: str, name: str | None) -> bool:
        """Name a run the queue holds; False if it no longer does (the name is then the
        caller's to store)."""
        with self._jobs_lock:
            job = self._jobs.get(run_id)
            if job is None:
                return False
            job.name = name
            return True

    def _execute(
        self, db_path: Path, job: Job, config: RunConfig, settings: Settings | None
    ) -> None:
        failure = None
        with self._run_lock:
            if self._stopping.is_set():
                failure = "stopped: the server shut down before the run started"
            else:
                with self._jobs_lock:
                    job.started = not job.stop.is_set()
                if not job.started:
                    failure = STOPPED_WAITING
            if failure is None:
                # A pause between ticks so a person can follow a fast run and stop it. It is
                # outside the core and the config, so it cannot change a result.
                live = settings is None or config.decider == "live"
                pause = 0.0 if live else settings.tick_pause_s

                saved_name = None

                def stop(_tick: int) -> bool:
                    # Saved as soon as the run has a row, so a crash does not lose the name.
                    nonlocal saved_name
                    if job.name != saved_name:  # a cleared name is saved too
                        saved_name = job.name
                        with closing(connect_writer(db_path)) as conn:
                            set_run_name(conn, job.run_id, saved_name)
                    if pause:
                        job.stop.wait(pause)
                    return self._stopping.is_set() or job.stop.is_set()

                try:
                    start_run(db_path, config, run_id=job.run_id, stop=stop, settings=settings)
                except Exception as e:
                    logger.exception("run %s failed", job.run_id)
                    failure = f"error: {e}"
        with self._jobs_lock:
            stored = failure is None or _stored(db_path, job.run_id)
            if stored:
                with closing(connect_writer(db_path)) as conn:
                    set_run_name(conn, job.run_id, job.name)
                del self._jobs[job.run_id]
            else:
                job.status = "stopped" if failure.startswith("stopped") else "failed"
                job.failure_reason = failure
        if failure is None and settings is not None and self.on_complete is not None:
            if config.decider == "live":
                self.on_complete(job.run_id, settings)

    def shutdown(self, wait_s: float = SHUTDOWN_WAIT_S) -> None:
        """Ask the running run to stop after its tick, and wait briefly for it."""
        self._stopping.set()
        if self._run_lock.acquire(timeout=wait_s):
            self._run_lock.release()
