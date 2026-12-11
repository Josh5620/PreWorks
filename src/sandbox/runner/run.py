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

Stage 3: a run with a decider ("rule", "scripted", "live" or "replay") advances through a
`decide.DecisionLoop`, which owns the agents' minds and makes the model calls between the
two halves of the tick; each tick's decisions, replies, triggers, memories, trust changes
and the mind's checkpoint are written in the same transaction as the world's. Without a
decider ("none") a run is exactly Stage 2. When a run with decisions completes, its lost-
decision rate and flags are recorded; more than 2% lost marks it invalid (D7), and readers
leave invalid runs out of comparisons.

Resume refuses unless the run is resumable (pending, running, stopped, or failed with a
resumable code), the stored configuration hashes to its recorded hash, the code version and
model constants match this code, and the last checkpoint's fingerprint recomputes to the
stored one. The population and destinations come from the stored setup rows, not from the
respondent table, so a resume never re-samples.
"""

import hashlib
import json
import math
import sqlite3
import uuid
from collections.abc import Callable
from contextlib import closing, suppress
from dataclasses import asdict, astuple, dataclass, field, replace
from pathlib import Path
from typing import Any

from sandbox import __version__
from sandbox.core import traffic
from sandbox.core.apply import decision_constants
from sandbox.core.mind import MindState
from sandbox.core.prompt import PROMPT_VERSION
from sandbox.core.state import (
    STATE_VERSION,
    WorldConfig,
    WorldState,
    canonical_json,
    initial_state,
    model_constants,
)
from sandbox.core.step import TickOutput, step
from sandbox.domain import burden
from sandbox.domain.citymap import (
    LAYOUTS,
    OLD_BLOCK,
    TOWN2_HEIGHT,
    TOWN2_SEED,
    TOWN2_WIDTH,
    TOWN_LAYOUT,
    CityMap,
    build_map,
)
from sandbox.domain.disruptions import Disruption, DisruptionType, PlacementError
from sandbox.domain.disruptions import validate_placement as _validate_one
from sandbox.domain.memory import MemoryKind, MemoryRecord
from sandbox.domain.population import AgentSpec, sample_population
from sandbox.domain.routine import Destinations, assign_destinations
from sandbox.providers.base import Provider
from sandbox.providers.errors import ProviderError
from sandbox.providers.models import DEEPSEEK_V41_FLASH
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
from sandbox.runner.decide import (
    REPAIR_TEMPERATURE,
    CallBudget,
    CallLog,
    DecisionLoop,
    InjectingProvider,
    LoopSettings,
    TickRows,
)
from sandbox.settings import Settings, get_settings
from sandbox.tables import SURVEY_DIR, SYNTHETIC_PATH, load_respondents

# Bump __version__ whenever a change alters what a run produces; the format versions are
# folded in so a change to the state, frame or schema format also refuses old resumes.
CODE_VERSION = (
    f"{__version__}+state{STATE_VERSION}.frames{frames.VERSION}.schema{db.SCHEMA_VERSION}"
)
CONFIG_VERSION = 1

# Failure codes a resume may retry; the others are deterministic or mean bad data.
RESUMABLE_FAILURES = frozenset(
    {"error", "config_mismatch", "provider_down", "spend_cap", "auth", "credit"}
)
RESUMABLE_STATUSES = frozenset({"pending", "running", "stopped"})

StopCallback = Callable[[int], bool]

# Stage 3 deciders; "none" is Stage 2's distance rule with no decisions.
DECIDERS = ("none", "rule", "scripted", "live", "replay")
ACTIVATIONS = ("gated", "full")
LOST_LIMIT = 0.02  # D7: a run with more lost decisions than this is invalid
# D7's accounting, shared by every query that counts decisions: a stored attempt is applied
# when it has no failure or only an out-of-range level (clamped and applied, D13), and the
# logical decision a decide row belongs to is its first attempt's tick (D7's re-queue is
# always made the tick after).
APPLIED = "(failure_reason IS NULL OR failure_reason = 'out_of_range')"
GROUP = "agent_id, tick - (attempt = 3)"
# A live run's default call cap, as a share of agent-ticks: the 40% budget plus margin when
# gated, every agent-tick plus reflections in full activation. Backstop for the spend cap
# when a provider leaves the cost out.
CALL_CAP_SHARE = {"gated": 0.5, "full": 1.2}
DEFAULT_MODEL = DEEPSEEK_V41_FLASH  # D1 working default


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


class AuthMissingError(RunError):
    code = "auth"


@dataclass(frozen=True)
class RunConfig:
    """What a run is asked to do. Everything else is derived from it and the code."""

    seed: int = 1
    n_agents: int = 40
    # Traffic-only agents (decided 2026-11-06): they fill the roads so disruptions cause
    # queues, without the cost of more AI residents. No mood, no decisions, not in the index.
    # 60 until 2026-11-11; 30 since, so everyday jams no longer push residents to the ceiling.
    # Tuned on town2 on 2026-11-18: 30 stays (docs/research/town2-runs.md).
    n_traffic: int = 30
    n_ticks: int = 80  # 20 days (decided 2026-12-09; 21 from 2026-12-04, 30 before)
    # New runs are on town2 (decided 2026-11-18); a grid run names its layout and block.
    map_seed: int = TOWN2_SEED
    map_width: int = TOWN2_WIDTH
    map_height: int = TOWN2_HEIGHT
    map_layout: str = TOWN_LAYOUT
    map_block: int | None = None
    # Hand edits to the street plan, (tile, kind) in order; empty for every run before them.
    map_edits: tuple[tuple[int, str], ...] = ()
    disruptions: tuple[Disruption, ...] = ()
    respondents_path: Path = field(default=SYNTHETIC_PATH, compare=False)
    distance_rule: bool = True
    # New runs reach only residents near a disruption (decided 2026-11-20); a stored record
    # with no "reach" key is the wide reach every earlier run used.
    reach: burden.Reach = burden.NEAR_REACH
    # New runs use the tuned upset rules and index scale (decided 2026-12-01); a stored
    # record with no "tuning" key is the legacy rules every earlier run used.
    tuning: burden.Tuning = burden.TUNED
    # Stage 3. `decider` "none" is Stage 2; the others decide through the model pipeline.
    # `inject` lists (tick, agent) first attempts answered with a garbled reply, to exercise
    # the repair path. spend_cap and call_cap are operational: not part of the config hash.
    decider: str = "none"
    model: str | None = None
    activation: str = "gated"
    memory: bool = True
    replay_of: str | None = None
    inject: tuple[tuple[int, int], ...] = ()
    spend_cap: float | None = field(default=None, compare=False)
    call_cap: int | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "disruptions", tuple(self.disruptions))
        object.__setattr__(self, "respondents_path", Path(self.respondents_path))
        object.__setattr__(self, "map_edits", tuple((int(t), str(k)) for t, k in self.map_edits))
        object.__setattr__(self, "inject", tuple(sorted((int(t), int(a)) for t, a in self.inject)))
        if self.n_agents < 1:
            raise ValueError("a run needs at least one agent")
        if self.n_traffic < 0:
            raise ValueError("n_traffic cannot be negative")
        if self.n_ticks < 0:
            raise ValueError("n_ticks cannot be negative")
        if self.map_layout not in LAYOUTS:
            raise ValueError(f"map_layout must be one of {LAYOUTS}")
        if (self.map_layout == "grid") == (self.map_block is None):
            raise ValueError("a grid map takes a block size and a town2 map takes none")
        if self.decider not in DECIDERS:
            raise ValueError(f"decider must be one of {DECIDERS}")
        if self.activation not in ACTIVATIONS:
            raise ValueError(f"activation must be one of {ACTIVATIONS}")
        if self.decider == "live" and not self.model:
            raise ValueError("a live run names its model")
        if self.decider == "replay" and not self.replay_of:
            raise ValueError("a replay names the run it replays")
        if self.decider == "none" and (
            self.inject or self.activation != "gated" or not self.memory
        ):
            raise ValueError("activation, memory and inject apply only to runs with a decider")
        if self.decider != "none" and not self.distance_rule:
            raise ValueError("the rule-off arm has no decider: decisions replace the rule")

    @property
    def decides(self) -> bool:
        return self.decider != "none"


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


def _map_record(c: RunConfig) -> dict[str, Any]:
    # The grid record keeps its original keys (no layout), so stored hashes still match.
    size = {"seed": c.map_seed, "width": c.map_width, "height": c.map_height}
    if c.map_layout == "grid":
        return {**size, "block": c.map_block}
    record = {"layout": c.map_layout, **size}
    if c.map_edits:  # only when present, so recorded hashes stay as they were
        record["edits"] = [[t, k] for t, k in c.map_edits]
    return record


def config_dict(run_config: RunConfig, respondents_sha256: str) -> dict[str, Any]:
    """The canonical configuration record: the request, the respondent table's digest and
    the model constants this code runs with. Disruptions in id order."""
    disruptions = sorted(run_config.disruptions, key=lambda d: d.disruption_id)
    record: dict[str, Any] = {
        "config_version": CONFIG_VERSION,
        "seed": run_config.seed,
        "n_agents": run_config.n_agents,
        "n_ticks": run_config.n_ticks,
        "map": _map_record(run_config),
        "respondents": {
            "name": run_config.respondents_path.name,
            "sha256": respondents_sha256,
        },
        "distance_rule": run_config.distance_rule,
        "disruptions": [_disruption_json(d) for d in disruptions],
        "constants": dict(model_constants()),
    }
    if run_config.reach != burden.WIDE_REACH:
        record["reach"] = asdict(run_config.reach)  # left out for the wide reach, as before
    if run_config.tuning != burden.LEGACY_TUNING:
        record["tuning"] = asdict(run_config.tuning)  # left out for the legacy rules
    if run_config.n_traffic:
        record["n_traffic"] = run_config.n_traffic  # left out at 0, as runs before it were
    if run_config.decides:
        record["decision"] = decision_record(run_config)
    return record


def decision_record(run_config: RunConfig) -> dict[str, Any]:
    """The decision block of a run's configuration (only for runs with a decider, so a
    Stage 2 run's configuration hash is unchanged)."""
    sampling = LoopSettings()
    return {
        "decider": run_config.decider,
        "model": run_config.model,
        "activation": run_config.activation,
        "memory": run_config.memory,
        "replay_of": run_config.replay_of,
        "inject": [list(k) for k in run_config.inject],
        "prompt_version": PROMPT_VERSION,
        "sampling": {
            "temperature": sampling.temperature,
            "top_p": sampling.top_p,
            "repair_temperature": REPAIR_TEMPERATURE,
            "max_tokens_decide": sampling.max_tokens_decide,
            "max_tokens_reflect": sampling.max_tokens_reflect,
        },
        "constants": dict(decision_constants()),
    }


def _record_block(m: dict[str, Any]) -> int | None:
    # A grid record without "block" predates 2026-11-06 (every 5 tiles); town2 has none.
    return m.get("block", OLD_BLOCK) if m.get("layout", "grid") == "grid" else None


def _record_reach(record: dict[str, Any]) -> burden.Reach:
    # A record without "reach" predates 2026-11-20: the wide reach, 12 + 8 x severity.
    reach = record.get("reach")
    return burden.WIDE_REACH if reach is None else burden.Reach(**reach)


def _record_tuning(record: dict[str, Any]) -> burden.Tuning:
    # A record without "tuning" predates 2026-12-01: the legacy rules.
    tuning = record.get("tuning")
    return burden.LEGACY_TUNING if tuning is None else burden.Tuning(**tuning)


def run_config_from_record(record: dict[str, Any]) -> RunConfig:
    """The RunConfig a stored configuration record was made from (the respondent table is
    found by name under survey/ and must still hash to the recorded digest)."""
    path = SURVEY_DIR / record["respondents"]["name"]
    if not path.is_file() or _file_sha256(path) != record["respondents"]["sha256"]:
        raise ConfigMismatchError(f"respondent table {path.name} is missing or has changed")
    decision = record.get("decision") or {}
    layout = record["map"].get("layout", "grid")
    return RunConfig(
        seed=record["seed"],
        n_agents=record["n_agents"],
        n_traffic=record.get("n_traffic", 0),
        n_ticks=record["n_ticks"],
        map_seed=record["map"]["seed"],
        map_width=record["map"]["width"],
        map_height=record["map"]["height"],
        map_layout=layout,
        map_block=_record_block(record["map"]),
        map_edits=tuple((t, k) for t, k in record["map"].get("edits", ())),
        disruptions=tuple(_disruption_from_json(d) for d in record["disruptions"]),
        respondents_path=path,
        distance_rule=record["distance_rule"],
        reach=_record_reach(record),
        tuning=_record_tuning(record),
        decider=decision.get("decider", "none"),
        model=decision.get("model"),
        activation=decision.get("activation", "gated"),
        memory=decision.get("memory", True),
        replay_of=decision.get("replay_of"),
        inject=tuple(tuple(k) for k in decision.get("inject", [])),
    )


def replay_config(db_path: Path, run_id: str) -> RunConfig:
    """The configuration that replays a stored run from its replay log: the run's own,
    with the replay decider. Injected faults are kept, so the injected attempts are marked
    and answered as before; every other reply comes from the log."""
    with closing(db.connect_reader(db_path)) as conn:
        row = conn.execute("SELECT config_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        raise RunNotFoundError(run_id)
    source = run_config_from_record(json.loads(row[0]))
    if not source.decides:
        raise RunError(f"run {run_id} made no decisions to replay")
    return replace(source, decider="replay", replay_of=run_id)


def _jsonable(data: dict[str, Any]) -> dict[str, Any]:
    """`data` as it reads back from the stored configuration JSON."""
    return json.loads(canonical_json(data))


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
    edits = tuple((t, k) for t, k in m.get("edits", ()))
    return build_map(
        m.get("layout", "grid"), m["seed"], m["width"], m["height"], _record_block(m), edits
    )


def validate_placements(city: CityMap, disruptions: tuple[Disruption, ...]) -> None:
    """Raise PlacementError unless every disruption can be placed alongside the others."""
    for d in disruptions:
        _validate_one(city, d, disruptions)


def _place_rows(city: CityMap) -> list[PlaceRow]:
    return [
        PlaceRow(p.place_id, p.kind.value, p.building, json.dumps(list(p.entrances)))
        for p in city.places
    ]


def _agent_rows(specs: tuple[AgentSpec, ...], dests: tuple[Destinations, ...]) -> list[AgentRow]:
    return [
        AgentRow(s.agent_id, s.respondent_id, s.code, d.home, d.work, json.dumps(d.shops))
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


def _replay_entries(db_path: Path, run_id: str) -> list[tuple]:
    with closing(db.connect_reader(db_path)) as conn:
        rows = conn.execute(
            "SELECT tick, agent_id, call_kind, attempt, prompt_hash, raw_reply, error_kind"
            " FROM decisions WHERE run_id = ? ORDER BY tick, agent_id, call_kind, attempt",
            (run_id,),
        ).fetchall()
    if not rows:
        raise RunError(f"run {run_id} has no replay log")
    return rows


def make_provider(
    decider: str,
    model: str | None,
    seed: int,
    settings: Settings,
    db_path: Path,
    replay_of: str | None = None,
) -> Provider:
    """The provider for a decider. Live calls need the OpenRouter key from the settings."""
    if decider == "rule":
        from sandbox.providers.rulebased import RuleBasedProvider

        return RuleBasedProvider()
    if decider == "scripted":
        from sandbox.providers.scripted import ScriptedProvider

        return ScriptedProvider(seed=seed)
    if decider == "replay":
        from sandbox.providers.replay import ReplayProvider

        assert replay_of is not None
        return ReplayProvider.from_rows(_replay_entries(db_path, replay_of))
    if decider == "live":
        from sandbox.providers.openrouter import ClientConfig, OpenRouterProvider

        key = settings.openrouter_api_key
        if key is None or not key.get_secret_value():
            raise AuthMissingError("no OpenRouter key is set (OPENROUTER_API_KEY)")
        assert model is not None
        return OpenRouterProvider(
            key.get_secret_value(),
            model,
            config=ClientConfig.from_settings(settings),
        )
    raise ValueError(f"no provider for decider {decider!r}")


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
    provider: Provider | None = None,
    settings: Settings | None = None,
) -> str:
    """Set up and run a new run to the end (or until `stop`); returns its run id.

    An invalid disruption placement or population is recorded as a failed run with no setup
    rows, then raised. A run with a decider uses `provider` when given (tests), else the
    one its decider names.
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
            specs = tuple(sample_population(respondents, run_config.n_agents, run_config.seed))
            everyone = assign_destinations(city, specs, run_config.seed, run_config.n_traffic)
            dests, traffic_dests = tuple(everyone[: len(specs)]), tuple(everyone[len(specs) :])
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
            reach=run_config.reach,
            tuning=run_config.tuning,
            decision_mode="pipeline" if run_config.decides else "none",
            traffic=traffic_dests,
        )
        loop = None
        try:
            if run_config.decides:
                try:
                    loop = _decision_loop(
                        db_path,
                        run_id,
                        record["decision"],
                        run_config.seed,
                        MindState.empty(s.agent_id for s in specs),
                        provider,
                        settings or get_settings(),
                        run_config.spend_cap,
                        run_config.call_cap,
                        record,
                    )
                except Exception as e:
                    _fail(conn, run_id, e, getattr(e, "code", "error"))
                    raise
            _loop(conn, run_id, cfg, initial_state(cfg), stop, loop)
        finally:
            if loop is not None:
                loop.provider.close()
                loop.log.close()
    return run_id


def _rule_answered(db_path: Path, decision: dict[str, Any]) -> bool:
    """Whether the run's replies are the rule-based provider's: a rule run, or a replay of
    one (its decision block names the source run)."""
    if decision["decider"] == "rule":
        return True
    if decision["decider"] != "replay" or not decision.get("replay_of"):
        return False
    with closing(db.connect_reader(db_path)) as conn:
        row = conn.execute(
            "SELECT config_json FROM runs WHERE run_id = ?", (decision["replay_of"],)
        ).fetchone()
    source = json.loads(row[0]).get("decision") if row else None
    return bool(source) and source.get("decider") == "rule"


def _decision_loop(
    db_path: Path,
    run_id: str,
    decision: dict[str, Any],
    seed: int,
    mind: MindState,
    provider: Provider | None,
    settings: Settings,
    spend_cap: float | None,
    call_cap: int | None,
    record: dict[str, Any],
    conn: sqlite3.Connection | None = None,
) -> DecisionLoop:
    """The decision loop for a run's decision block, with its provider, call log and caps.

    A live run with no caps given gets the configured spend cap (U4) and a call cap of
    CALL_CAP_SHARE x agent-ticks. On a resume (`conn` given) the budget starts from every
    call already made: the call log's totals, or the stored decisions' if those are larger.
    """
    if provider is None:
        provider = make_provider(
            decision["decider"],
            decision["model"],
            seed,
            settings,
            db_path,
            decision.get("replay_of"),
        )
    inject = [tuple(k) for k in decision.get("inject", [])]
    if inject:
        provider = InjectingProvider(provider, inject)
    if decision["decider"] == "live":
        if spend_cap is None:
            spend_cap = settings.spend_cap_usd
        if call_cap is None:
            share = CALL_CAP_SHARE[decision["activation"]]
            call_cap = math.ceil(share * record["n_agents"] * record["n_ticks"])
    budget = CallBudget(spend_cap, call_cap)
    log_dir = db.resolve_db_path(settings.call_log_dir)
    if conn is not None:
        spent, calls, missing = CallLog.totals(log_dir, run_id)
        stored_spent, stored_calls = conn.execute(
            "SELECT COALESCE(SUM(cost), 0), COUNT(*) FROM decisions WHERE run_id = ?", (run_id,)
        ).fetchone()
        budget.spent = max(spent, float(stored_spent))
        budget.calls = max(calls, int(stored_calls))
        budget.missing_cost = missing
    log = CallLog.open(log_dir, run_id)
    loop_settings = LoopSettings(
        full_activation=decision["activation"] == "full",
        memory_on=bool(decision["memory"]),
        charge_to_level=not _rule_answered(db_path, decision),
    )
    return DecisionLoop(provider, mind, settings=loop_settings, budget=budget, log=log)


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
    decision = record.get("decision")
    if decision is not None:
        if decision["prompt_version"] != PROMPT_VERSION:
            raise ConfigMismatchError(
                f"run was made with prompt {decision['prompt_version']}, this is {PROMPT_VERSION}"
            )
        if decision["constants"] != _jsonable(dict(decision_constants())):
            raise ConfigMismatchError("the decision constants differ from the run's")
    city = _generate(record)
    if city.fingerprint() != run["map_fingerprint"]:
        raise ConfigMismatchError("the regenerated map differs from the run's")
    return record, city


def _load_world(
    conn: sqlite3.Connection, run_id: str, record: dict[str, Any], city: CityMap
) -> WorldConfig:
    """The run's world from its configuration and its stored population and destinations.
    Traffic-only agents are not stored: their routines are drawn again from the map and seed,
    which gives the same ones (`assign_destinations` draws them after the residents)."""
    specs, dests = [], []
    for agent_id, respondent_id, code, home, work, shops in conn.execute(
        "SELECT agent_id, respondent_id, code, home_place, work_place, shops_json"
        " FROM agents WHERE run_id = ? ORDER BY agent_id",
        (run_id,),
    ):
        specs.append(AgentSpec(agent_id, respondent_id, code))
        dests.append(Destinations(home, work, tuple(json.loads(shops))))
    if len(specs) != record["n_agents"]:
        raise ConfigMismatchError(f"{len(specs)} stored agents, config says {record['n_agents']}")
    disruptions = tuple(_disruption_from_json(d) for d in record["disruptions"])
    n_traffic = record.get("n_traffic", 0)
    traffic = assign_destinations(city, specs, record["seed"], n_traffic)[len(specs) :]
    return WorldConfig(
        city,
        tuple(specs),
        tuple(dests),
        disruptions,
        seed=record["seed"],
        n_ticks=record["n_ticks"],
        distance_rule=bool(record["distance_rule"]),
        reach=_record_reach(record),
        tuning=_record_tuning(record),
        decision_mode="pipeline" if record.get("decision") else "none",
        traffic=tuple(traffic),
    )


def _load_mind(
    conn: sqlite3.Connection, run_id: str, last_tick: int | None, cfg: WorldConfig
) -> MindState:
    """The minds after the last written tick: the checkpoint's small state plus every
    stored memory, checked against the checkpoint's hash chain and fingerprint."""
    if last_tick is None:
        return MindState.empty(s.agent_id for s in cfg.specs)
    row = conn.execute(
        "SELECT mind_json, mind_fingerprint FROM checkpoints WHERE run_id = ? AND tick = ?",
        (run_id, last_tick),
    ).fetchone()
    if row is None or row[0] is None:
        raise CheckpointMismatchError(f"no mind checkpoint for the last written tick {last_tick}")
    memories = [
        MemoryRecord(mid, aid, tick, MemoryKind(kind), content, importance, source, disruption)
        for mid, aid, tick, kind, content, importance, source, disruption in conn.execute(
            "SELECT memory_id, agent_id, tick, kind, content, importance, source_agent,"
            " disruption_id FROM memories WHERE run_id = ? ORDER BY memory_id",
            (run_id,),
        )
    ]
    try:
        mind = MindState.from_json(row[0], memories)
    except (ValueError, KeyError, TypeError) as e:
        raise CheckpointMismatchError(f"mind checkpoint at tick {last_tick}: {e}") from e
    if mind.fingerprint() != row[1]:
        raise CheckpointMismatchError(f"mind checkpoint at tick {last_tick} does not recompute")
    return mind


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
    provider: Provider | None = None,
    settings: Settings | None = None,
    spend_cap: float | None = None,
    call_cap: int | None = None,
) -> str:
    """Continue a run from its last checkpoint to the end (or until `stop`).

    A run with decisions continues with its minds from the checkpoint, its provider (or
    `provider`), and caps counted from the calls already stored.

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
            mind = (
                _load_mind(conn, run_id, run["last_tick"], cfg) if record.get("decision") else None
            )
        except RunError as e:
            _fail(conn, run_id, e, e.code)
            raise
        loop = None
        try:
            if mind is not None:
                try:
                    loop = _decision_loop(
                        db_path,
                        run_id,
                        record["decision"],
                        record["seed"],
                        mind,
                        provider,
                        settings or get_settings(),
                        spend_cap,
                        call_cap,
                        record,
                        conn=conn,
                    )
                except Exception as e:
                    _fail(conn, run_id, e, getattr(e, "code", "error"))
                    raise
            db.set_run_status(conn, run_id, "running")
            _loop(conn, run_id, cfg, state, stop, loop)
        finally:
            if loop is not None:
                loop.provider.close()
                loop.log.close()
    return run_id


# The loop ---------------------------------------------------------------------------------


def _position(code: int) -> frames.Position:
    place = traffic.place_at(code)
    return frames.OnRoad(code) if place is None else frames.InPlace(place)


def _frame_blob(out: TickOutput) -> bytes | None:
    if out.positions is None:
        return None
    return frames.encode_frames([[_position(p) for p in row] for row in out.positions])


def _write(
    conn: sqlite3.Connection,
    run_id: str,
    out: TickOutput,
    state: WorldState,
    rows: TickRows | None = None,
) -> None:
    extra: dict[str, Any] = {}
    mind_json = mind_fingerprint = None
    if rows is not None:
        extra = {
            "decision_rows": rows.decisions,
            "trigger_rows": rows.triggers,
            "memory_rows": rows.memories,
        }
        mind_json, mind_fingerprint = rows.mind_json, rows.mind_fingerprint
    db.write_tick(
        conn,
        run_id,
        out.tick,
        [AgentTickRow(*astuple(a)) for a in out.agents],
        [StimulusRow(*astuple(s)) for s in out.stimuli],
        [IndexRow("all", out.index)],
        _frame_blob(out),
        Checkpoint(state.to_json(), state.fingerprint(), mind_json, mind_fingerprint),
        **extra,
    )


def decision_stats(conn: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    """A run's D7 accounting from its stored decisions. A logical decision is an agent's
    first attempt and what followed it: the same-tick repair and the re-queue, which is
    always made the next tick (one call per agent per tick, re-queues first). It is lost
    when none of its attempts was applied (failed after the re-queue, dropped as stale, or
    still pending when the run ended)."""
    decide = conn.execute(
        f"SELECT COUNT(*), COALESCE(SUM(1 - ok), 0) FROM (SELECT MAX(CASE WHEN {APPLIED}"
        " THEN 1 ELSE 0 END) AS ok FROM decisions WHERE run_id = ? AND call_kind = 'decide'"
        f" GROUP BY {GROUP})",
        (run_id,),
    ).fetchone()
    reflect = conn.execute(
        f"SELECT COUNT(*), COALESCE(SUM(1 - ok), 0) FROM (SELECT MAX(CASE WHEN {APPLIED}"
        " THEN 1 ELSE 0 END) AS ok FROM decisions WHERE run_id = ? AND call_kind = 'reflect'"
        " GROUP BY agent_id, tick)",
        (run_id,),
    ).fetchone()
    calls, cost = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(cost), 0) FROM decisions WHERE run_id = ?", (run_id,)
    ).fetchone()
    logical, lost = int(decide[0]), int(decide[1])
    return {
        "decisions": logical,
        "lost": lost,
        "lost_rate": lost / logical if logical else 0.0,
        "reflections": int(reflect[0]),
        "reflections_lost": int(reflect[1]),
        "calls": int(calls),
        "cost": float(cost),
    }


def _finish_decisions(conn: sqlite3.Connection, run_id: str, loop: DecisionLoop) -> None:
    stats = decision_stats(conn, run_id)
    flags: dict[str, Any] = {k: v for k, v in stats.items() if k != "lost_rate"}
    flags["invalid"] = stats["lost_rate"] > LOST_LIMIT
    if getattr(getattr(loop.provider, "inner", loop.provider), "fell_back", False):
        flags["output_fallback"] = True
    db.set_run_stats(
        conn,
        run_id,
        lost_rate=stats["lost_rate"],
        flags_json=json.dumps(flags, sort_keys=True),
        final_mind_fingerprint=loop.mind.fingerprint(),
    )


def _loop(
    conn: sqlite3.Connection,
    run_id: str,
    cfg: WorldConfig,
    state: WorldState,
    stop: StopCallback | None,
    loop: DecisionLoop | None = None,
) -> None:
    """Step and store every remaining tick, then mark the run complete. One tick, one
    transaction; the status is set only after the work it describes is stored."""
    try:
        while state.tick < cfg.n_ticks:
            if loop is None:
                state, out = step(cfg, state)
                _write(conn, run_id, out, state)
            else:
                state, out, rows = loop.tick(cfg, state)
                _write(conn, run_id, out, state, rows)
            if stop is not None and state.tick < cfg.n_ticks and stop(out.tick):
                db.set_run_status(conn, run_id, "stopped", f"stopped after tick {out.tick}")
                return
        if loop is not None:
            _finish_decisions(conn, run_id, loop)
        db.set_run_status(conn, run_id, "complete", final_fingerprint=state.fingerprint())
    except traffic.GridlockError as e:
        _fail(conn, run_id, e, "gridlock")
        raise
    except ProviderError as e:
        _fail(conn, run_id, e, e.code)
        raise
    except KeyboardInterrupt:
        with suppress(Exception):
            db.set_run_status(conn, run_id, "stopped", "interrupted")
        raise
    except Exception as e:
        _fail(conn, run_id, e, e.code if isinstance(e, RunError) else "error")
        raise
