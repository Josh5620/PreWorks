"""Start and resume runs: the single tick loop, its checkpoints and typed statuses.

A run is set up once (map, population, destinations, disruptions; all stored) and then
advanced by `_loop`, the only loop: each tick calls `core.step.step` and writes that tick's
rows, frame and checkpoint in one transaction (`db.write_tick`). Start and resume share the
loop, so a resumed run continues exactly where the last whole tick left it.

Statuses: `running` while ticks are written; `complete` with the final fingerprint once the
last tick is stored; `stopped` when the caller's `stop` callback asks for it (or on Ctrl-C);
`failed` with a reason otherwise. A failure reason starts with a code, `"<code>: <detail>"`.
Failures are loud: the error is raised after the status is recorded, and a run is never
marked complete after an error.

Resume refuses unless the run is resumable (pending, running, stopped, or failed with a
resumable code), the stored configuration hashes to its recorded hash, the code version and
model constants match this code, and the last checkpoint's fingerprint recomputes to the
stored one. The population and destinations come from the stored setup rows, not from the
respondent table, so a resume never re-samples.
"""

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Callable
from contextlib import closing, suppress
from dataclasses import astuple, dataclass, field
from pathlib import Path
from typing import Any

from sandbox import __version__
from sandbox.core import traffic
from sandbox.core.state import (
    STATE_VERSION,
    WorldConfig,
    WorldState,
    canonical_json,
    initial_state,
    model_constants,
)
from sandbox.core.step import TickOutput, step
from sandbox.domain.citymap import CityMap, generate_map
from sandbox.domain.disruptions import Disruption, DisruptionType, PlacementError
from sandbox.domain.disruptions import validate_placement as _validate_one
from sandbox.domain.population import MATCH_GATE, AgentSpec, sample_population
from sandbox.domain.routine import Destinations, assign_destinations
from sandbox.runner import db, frames
from sandbox.runner.db import (
    AgentRow,
    AgentTickRow,
    Checkpoint,
    DisruptionRow,
    IndexRow,
    PlaceRow,
    RunRow,
    StimulusRow,
)
from sandbox.tables import SYNTHETIC_PATH, load_respondents

# Bump __version__ whenever a change alters what a run produces; the format versions are
# folded in so a change to the state, frame or schema format also refuses old resumes.
CODE_VERSION = (
    f"{__version__}+state{STATE_VERSION}.frames{frames.VERSION}.schema{db.SCHEMA_VERSION}"
)
CONFIG_VERSION = 1

# Failure codes a resume may retry; the others are deterministic or mean bad data.
RESUMABLE_FAILURES = frozenset({"error", "config_mismatch"})
RESUMABLE_STATUSES = frozenset({"pending", "running", "stopped"})

StopCallback = Callable[[int], bool]


class RunError(RuntimeError):
    """A run could not start, continue or finish. `code` prefixes the failure reason."""

    code = "error"


class ConfigMismatchError(RunError):
    code = "config_mismatch"


class CheckpointMismatchError(RunError):
    code = "checkpoint_mismatch"


class NotResumableError(RunError):
    code = "not_resumable"


class RunNotFoundError(RunError):
    code = "not_found"


@dataclass(frozen=True)
class RunConfig:
    """What a run is asked to do. Everything else is derived from it and the code."""

    seed: int = 1
    n_agents: int = 40
    n_ticks: int = 120
    map_seed: int = 1
    map_width: int = 41
    map_height: int = 31
    disruptions: tuple[Disruption, ...] = ()
    respondents_path: Path = field(default=SYNTHETIC_PATH, compare=False)
    gate: float | None = MATCH_GATE
    distance_rule: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "disruptions", tuple(self.disruptions))
        object.__setattr__(self, "respondents_path", Path(self.respondents_path))
        if self.n_agents < 1:
            raise ValueError("a run needs at least one agent")
        if self.n_ticks < 0:
            raise ValueError("n_ticks cannot be negative")


def _disruption_json(d: Disruption) -> dict[str, Any]:
    return {
        "disruption_id": d.disruption_id,
        "kind": d.kind.value,
        "severity": d.severity,
        "start_tick": d.start_tick,
        "duration": d.duration,
        "tiles": list(d.tiles),
        "place_id": d.place_id,
    }


def _disruption_from_json(data: dict[str, Any]) -> Disruption:
    return Disruption(
        disruption_id=int(data["disruption_id"]),
        kind=DisruptionType(data["kind"]),
        severity=float(data["severity"]),
        start_tick=int(data["start_tick"]),
        duration=int(data["duration"]),
        tiles=tuple(int(t) for t in data["tiles"]),
        place_id=None if data["place_id"] is None else int(data["place_id"]),
    )


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def config_dict(run_config: RunConfig, respondents_sha256: str) -> dict[str, Any]:
    """The canonical configuration record: the request, the respondent table's digest and
    the model constants this code runs with. Disruptions in id order."""
    disruptions = sorted(run_config.disruptions, key=lambda d: d.disruption_id)
    return {
        "config_version": CONFIG_VERSION,
        "seed": run_config.seed,
        "n_agents": run_config.n_agents,
        "n_ticks": run_config.n_ticks,
        "map": {
            "seed": run_config.map_seed,
            "width": run_config.map_width,
            "height": run_config.map_height,
        },
        "respondents": {
            "name": run_config.respondents_path.name,
            "sha256": respondents_sha256,
        },
        "gate": run_config.gate,
        "distance_rule": run_config.distance_rule,
        "disruptions": [_disruption_json(d) for d in disruptions],
        "constants": dict(model_constants()),
    }


def hash_config(config_json: str) -> str:
    return hashlib.sha256(config_json.encode()).hexdigest()


def config_hash(run_config: RunConfig) -> str:
    """SHA-256 of the run's canonical configuration JSON."""
    record = config_dict(run_config, _file_sha256(run_config.respondents_path))
    return hash_config(canonical_json(record))


def new_run_id() -> str:
    return f"run-{uuid.uuid4().hex[:12]}"


# Setup ------------------------------------------------------------------------------------


def _generate(cfg: dict[str, Any]) -> CityMap:
    m = cfg["map"]
    return generate_map(m["seed"], width=m["width"], height=m["height"])


def validate_placements(city: CityMap, disruptions: tuple[Disruption, ...]) -> None:
    """Raise PlacementError unless every disruption can be placed alongside the others."""
    for d in disruptions:
        _validate_one(city, d, disruptions)


def _place_rows(city: CityMap) -> list[PlaceRow]:
    return [
        PlaceRow(p.place_id, p.kind.value, p.building, p.zone, json.dumps(list(p.entrances)))
        for p in city.places
    ]


def _agent_rows(specs: tuple[AgentSpec, ...], dests: tuple[Destinations, ...]) -> list[AgentRow]:
    return [
        AgentRow(s.agent_id, s.respondent_id, s.code, s.zone, d.home, d.work, json.dumps(d.shops))
        for s, d in zip(specs, dests, strict=True)
    ]


def _disruption_rows(disruptions: tuple[Disruption, ...]) -> list[DisruptionRow]:
    return [
        DisruptionRow(
            d.disruption_id,
            d.kind.value,
            d.severity,
            d.start_tick,
            d.duration,
            json.dumps(list(d.tiles)),
            d.place_id,
        )
        for d in disruptions
    ]


def _fail(conn: sqlite3.Connection, run_id: str, error: BaseException, code: str) -> None:
    """Record a failure; never hide the original error if recording it fails too."""
    try:
        db.set_run_status(conn, run_id, "failed", f"{code}: {error}")
    except Exception as record_error:  # pragma: no cover - only when the database is broken
        error.add_note(f"recording the failure also failed: {record_error!r}")


def start_run(
    db_path: Path,
    run_config: RunConfig,
    *,
    run_id: str | None = None,
    stop: StopCallback | None = None,
) -> str:
    """Set up and run a new run to the end (or until `stop`); returns its run id.

    An invalid disruption placement or population is recorded as a failed run with no setup
    rows, then raised.
    """
    run_id = run_id or new_run_id()
    record = config_dict(run_config, _file_sha256(run_config.respondents_path))
    config_json = canonical_json(record)
    city = _generate(record)
    run_row = RunRow(
        run_id,
        config_json,
        hash_config(config_json),
        run_config.seed,
        run_config.map_seed,
        city.fingerprint(),
        CODE_VERSION,
    )
    disruptions = tuple(sorted(run_config.disruptions, key=lambda d: d.disruption_id))
    with closing(db.connect_writer(db_path)) as conn:
        try:
            validate_placements(city, disruptions)
            respondents = load_respondents(run_config.respondents_path)
            specs = tuple(
                sample_population(
                    respondents, run_config.n_agents, run_config.seed, gate=run_config.gate
                )
            )
            dests = tuple(assign_destinations(city, specs, run_config.seed))
        except (PlacementError, ValueError) as e:
            code = "placement" if isinstance(e, PlacementError) else "setup"
            db.insert_run(conn, run_row, (), (), ())
            _fail(conn, run_id, e, code)
            raise
        db.insert_run(
            conn,
            run_row,
            _place_rows(city),
            _agent_rows(specs, dests),
            _disruption_rows(disruptions),
        )
        db.set_run_status(conn, run_id, "running")
        cfg = WorldConfig(
            city,
            specs,
            dests,
            disruptions,
            seed=run_config.seed,
            n_ticks=run_config.n_ticks,
            distance_rule=run_config.distance_rule,
        )
        _loop(conn, run_id, cfg, initial_state(cfg), stop)
    return run_id


# Resume -----------------------------------------------------------------------------------


def _run_record(conn: sqlite3.Connection, run_id: str) -> sqlite3.Row:
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    finally:
        conn.row_factory = None
    if row is None:
        raise RunNotFoundError(run_id)
    return row


def _resumable(status: str, reason: str | None) -> bool:
    if status in RESUMABLE_STATUSES:
        return True
    code = (reason or "").split(":", 1)[0]
    return status == "failed" and code in RESUMABLE_FAILURES


def _check_config(run: sqlite3.Row, expected: RunConfig | None) -> tuple[dict[str, Any], CityMap]:
    """The stored configuration and its regenerated map, once they are shown to match this
    code (and `expected`, when given)."""
    if hash_config(run["config_json"]) != run["config_hash"]:
        raise ConfigMismatchError("the stored configuration does not match its recorded hash")
    if expected is not None and config_hash(expected) != run["config_hash"]:
        raise ConfigMismatchError("the given configuration does not match the run's hash")
    if run["code_version"] != CODE_VERSION:
        raise ConfigMismatchError(
            f"run was made by code version {run['code_version']}, this is {CODE_VERSION}"
        )
    record = json.loads(run["config_json"])
    if record.get("config_version") != CONFIG_VERSION:
        raise ConfigMismatchError(f"config version {record.get('config_version')}")
    if record["constants"] != dict(model_constants()):
        raise ConfigMismatchError("the model constants differ from the run's")
    city = _generate(record)
    if city.fingerprint() != run["map_fingerprint"]:
        raise ConfigMismatchError("the regenerated map differs from the run's")
    return record, city


def _load_world(
    conn: sqlite3.Connection, run_id: str, record: dict[str, Any], city: CityMap
) -> WorldConfig:
    """The run's world from its configuration and its stored population and destinations."""
    specs, dests = [], []
    for agent_id, respondent_id, code, zone, home, work, shops in conn.execute(
        "SELECT agent_id, respondent_id, code, zone, home_place, work_place, shops_json"
        " FROM agents WHERE run_id = ? ORDER BY agent_id",
        (run_id,),
    ):
        specs.append(AgentSpec(agent_id, respondent_id, code, zone))
        dests.append(Destinations(home, work, tuple(json.loads(shops))))
    if len(specs) != record["n_agents"]:
        raise ConfigMismatchError(f"{len(specs)} stored agents, config says {record['n_agents']}")
    disruptions = tuple(_disruption_from_json(d) for d in record["disruptions"])
    return WorldConfig(
        city,
        tuple(specs),
        tuple(dests),
        disruptions,
        seed=record["seed"],
        n_ticks=record["n_ticks"],
        distance_rule=bool(record["distance_rule"]),
    )


def _load_checkpoint(
    conn: sqlite3.Connection, run_id: str, last_tick: int | None, cfg: WorldConfig
) -> WorldState:
    """The state after the last written tick, its fingerprint recomputed and checked."""
    if last_tick is None:
        return initial_state(cfg)
    row = conn.execute(
        "SELECT state_json, fingerprint FROM checkpoints WHERE run_id = ? AND tick = ?",
        (run_id, last_tick),
    ).fetchone()
    if row is None:
        raise CheckpointMismatchError(f"no checkpoint for the last written tick {last_tick}")
    try:
        state = WorldState.from_json(row[0])
    except (ValueError, KeyError, TypeError) as e:
        raise CheckpointMismatchError(f"checkpoint at tick {last_tick} is unreadable: {e}") from e
    if state.tick != last_tick + 1:
        raise CheckpointMismatchError(f"checkpoint for tick {last_tick} holds tick {state.tick}")
    if state.fingerprint() != row[1]:
        raise CheckpointMismatchError(
            f"checkpoint at tick {last_tick} recomputes to {state.fingerprint()}, stored {row[1]}"
        )
    return state


def resume_run(
    db_path: Path,
    run_id: str,
    *,
    run_config: RunConfig | None = None,
    stop: StopCallback | None = None,
) -> str:
    """Continue a run from its last checkpoint to the end (or until `stop`).

    Raises NotResumableError (status unchanged) for a complete or unrecoverably failed run;
    ConfigMismatchError or CheckpointMismatchError (status failed) when the stored run does
    not match this code or `run_config`, or its checkpoint does not match its fingerprint.
    """
    with closing(db.connect_writer(db_path)) as conn:
        run = _run_record(conn, run_id)
        if not _resumable(run["status"], run["failure_reason"]):
            raise NotResumableError(
                f"run {run_id} is {run['status']}"
                + (f" ({run['failure_reason']})" if run["failure_reason"] else "")
            )
        try:
            record, city = _check_config(run, run_config)
            cfg = _load_world(conn, run_id, record, city)
            state = _load_checkpoint(conn, run_id, run["last_tick"], cfg)
        except RunError as e:
            _fail(conn, run_id, e, e.code)
            raise
        db.set_run_status(conn, run_id, "running")
        _loop(conn, run_id, cfg, state, stop)
    return run_id


# The loop ---------------------------------------------------------------------------------


def _position(code: int) -> frames.Position:
    place = traffic.place_at(code)
    return frames.OnRoad(code) if place is None else frames.InPlace(place)


def _frame_blob(out: TickOutput) -> bytes | None:
    if out.positions is None:
        return None
    return frames.encode_frames([[_position(p) for p in row] for row in out.positions])


def _write(conn: sqlite3.Connection, run_id: str, out: TickOutput, state: WorldState) -> None:
    db.write_tick(
        conn,
        run_id,
        out.tick,
        [AgentTickRow(*astuple(a)) for a in out.agents],
        [StimulusRow(*astuple(s)) for s in out.stimuli],
        [IndexRow(i.scope, i.value) for i in out.index],
        _frame_blob(out),
        Checkpoint(state.to_json(), state.fingerprint()),
    )


def _loop(
    conn: sqlite3.Connection,
    run_id: str,
    cfg: WorldConfig,
    state: WorldState,
    stop: StopCallback | None,
) -> None:
    """Step and store every remaining tick, then mark the run complete. One tick, one
    transaction; the status is set only after the work it describes is stored."""
    try:
        while state.tick < cfg.n_ticks:
            state, out = step(cfg, state)
            _write(conn, run_id, out, state)
            if stop is not None and state.tick < cfg.n_ticks and stop(out.tick):
                db.set_run_status(conn, run_id, "stopped", f"stopped after tick {out.tick}")
                return
    except traffic.GridlockError as e:
        _fail(conn, run_id, e, "gridlock")
        raise
    except KeyboardInterrupt:
        with suppress(Exception):
            db.set_run_status(conn, run_id, "stopped", "interrupted")
        raise
    except Exception as e:
        _fail(conn, run_id, e, e.code if isinstance(e, RunError) else "error")
        raise
    db.set_run_status(conn, run_id, "complete", final_fingerprint=state.fingerprint())
