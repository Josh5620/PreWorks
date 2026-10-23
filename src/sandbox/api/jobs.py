"""Runs started from the API: checked in the request, then run on a background thread.

`check_request` does the runner's own setup checks (disruption placement, population gate)
before anything is stored, so a bad request is refused with nothing created. `RunQueue`
runs accepted runs one at a time (a lock serialises them; the database has one writer)
and remembers each run until the runner has stored its row, so a queued run can be shown
before it reaches the database. Shutting the queue down asks the running run to stop after
its current tick (status `stopped`, resumable from the CLI).
"""

import hashlib
import logging
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from sandbox.api.schemas import RunRequest
from sandbox.domain.citymap import CityMap, MapError, generate_map
from sandbox.domain.disruptions import Disruption, DisruptionType, PlacementError
from sandbox.domain.population import sample_population
from sandbox.runner import readers
from sandbox.runner.db import RunStatus
from sandbox.runner.run import RunConfig, config_dict, start_run, validate_placements
from sandbox.tables import load_respondents

logger = logging.getLogger(__name__)
SHUTDOWN_WAIT_S = 10.0


class RequestError(ValueError):
    """A run request the runner would refuse. The message starts with the runner's failure
    code: `"placement: ..."` or `"setup: ..."`."""


@lru_cache(maxsize=16)
def city_for(map_seed: int) -> CityMap:
    """The map for a seed at the default size (cached; maps are immutable)."""
    return generate_map(map_seed)


def run_config(body: RunRequest) -> RunConfig:
    """The runner's configuration for a request; disruption ids follow the list order."""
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
    try:
        city = city_for(body.map_seed)
    except MapError as e:
        raise RequestError(f"setup: {e}") from e
    return RunConfig(
        seed=body.seed,
        n_agents=body.agents,
        n_ticks=body.ticks,
        map_seed=body.map_seed,
        map_width=city.width,
        map_height=city.height,
        disruptions=disruptions,
        distance_rule=body.distance_rule,
    )


def check_request(body: RunRequest) -> RunConfig:
    """The request as a RunConfig, once its placements and population pass the same checks
    `start_run` makes. Raises RequestError otherwise; stores nothing."""
    config = run_config(body)
    try:
        validate_placements(city_for(config.map_seed), config.disruptions)
    except PlacementError as e:
        raise RequestError(f"placement: {e}") from e
    try:
        respondents = load_respondents(config.respondents_path)
        sample_population(respondents, config.n_agents, config.seed, gate=config.gate)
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
    status: RunStatus = "pending"
    failure_reason: str | None = None


def _stored(db_path: Path, run_id: str) -> bool:
    try:
        with readers.open_reader(db_path) as conn:
            return readers.run_summary(conn, run_id) is not None
    except FileNotFoundError:
        return False


class RunQueue:
    def __init__(self) -> None:
        self._run_lock = threading.Lock()
        self._jobs_lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._stopping = threading.Event()

    def submit(self, db_path: Path, run_id: str, config: RunConfig) -> Job:
        """Queue a checked run; returns at once."""
        job = Job(run_id, config.n_ticks, config_record(config))
        with self._jobs_lock:
            self._jobs[run_id] = job
        threading.Thread(
            target=self._execute, args=(db_path, job, config), name=run_id, daemon=True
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

    def _stop(self, _tick: int) -> bool:
        return self._stopping.is_set()

    def _execute(self, db_path: Path, job: Job, config: RunConfig) -> None:
        failure = None
        with self._run_lock:
            if self._stopping.is_set():
                failure = "stopped: the server shut down before the run started"
            else:
                try:
                    start_run(db_path, config, run_id=job.run_id, stop=self._stop)
                except Exception as e:
                    logger.exception("run %s failed", job.run_id)
                    failure = f"error: {e}"
        with self._jobs_lock:
            if failure is None or _stored(db_path, job.run_id):
                del self._jobs[job.run_id]
            else:
                job.status = "stopped" if failure.startswith("stopped") else "failed"
                job.failure_reason = failure

    def shutdown(self, wait_s: float = SHUTDOWN_WAIT_S) -> None:
        """Ask the running run to stop after its tick, and wait briefly for it."""
        self._stopping.set()
        if self._run_lock.acquire(timeout=wait_s):
            self._run_lock.release()
