"""World state between ticks, the run's fixed configuration, and the checkpoint form.

No random state crosses a tick: every per-tick draw comes from a stream keyed by name and
tick, so the state holds no generator. The canonical form keeps an empty `rng` entry for
Stage 3. Checkpoints store full-precision floats; only the fingerprint rounds them.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sandbox.core import traffic
from sandbox.core.routing import Router
from sandbox.domain import burden, routine
from sandbox.domain.citymap import CityMap
from sandbox.domain.disruptions import Disruption
from sandbox.domain.persona import Persona, decode
from sandbox.domain.population import AgentSpec
from sandbox.domain.routine import Destinations

STATE_VERSION = 1
FINGERPRINT_DECIMALS = 9
DECISION_MODES = ("none", "pipeline")


def model_constants() -> tuple[tuple[str, float | int], ...]:
    """The provisional numbers a run uses, by name, for the run's configuration record."""
    return (
        ("arrival_bound", traffic.ARRIVAL_BOUND),
        ("calm_onset_max", burden.CALM_ONSET_MAX),
        ("decay_area", burden.DECAY[2]),
        ("decay_nearby", burden.DECAY[1]),
        ("decay_street", burden.DECAY[0]),
        ("max_departure", traffic.MAX_DEPARTURE),
        ("nearest_shops", routine.NEAREST_SHOPS),
        ("onset_cap", burden.ONSET_CAP),
        ("onset_scale", burden.ONSET_SCALE),
        ("reactive_onset_min", burden.REACTIVE_ONSET_MIN),
        ("reactive_severity", burden.REACTIVE_SEVERITY),
        ("replan_after", traffic.REPLAN_AFTER),
        ("replan_max_extra", traffic.REPLAN_MAX_EXTRA),
        ("steps", traffic.STEPS),
        ("traffic_cost_cap", burden.TRAFFIC_COST_CAP),
        ("traffic_cost_per_step", burden.TRAFFIC_COST_PER_STEP),
        ("work_radius", routine.WORK_RADIUS),
    )


@dataclass(frozen=True)
class AgentState:
    """One agent between ticks. `leader` is the disruption leading its stimulus (None when
    nothing reaches it) and `charged` the largest onset increase charged under it."""

    agent_id: int
    place_id: int
    burden: float
    charged: float = 0.0
    leader: int | None = None


@dataclass(frozen=True)
class WorldState:
    """The world after `tick` ticks; `tick` is also the next tick to run. `traffic` is the
    place each traffic-only agent is in, in the order of `WorldConfig.traffic`."""

    tick: int
    agents: tuple[AgentState, ...]
    traffic: tuple[int, ...] = ()

    def to_canonical(self) -> dict[str, Any]:
        """A JSON-able dict with agents in id order and floats at full precision. `traffic`
        appears only when there are traffic-only agents, so older states keep their form."""
        data = {
            "version": STATE_VERSION,
            "tick": self.tick,
            "agents": [
                {
                    "agent_id": a.agent_id,
                    "place_id": a.place_id,
                    "burden": a.burden,
                    "charged": a.charged,
                    "leader": a.leader,
                }
                for a in sorted(self.agents, key=lambda a: a.agent_id)
            ],
            "rng": {},
        }
        if self.traffic:
            data["traffic"] = list(self.traffic)
        return data

    @classmethod
    def from_canonical(cls, data: dict[str, Any]) -> "WorldState":
        if data.get("version") != STATE_VERSION:
            raise ValueError(f"state version {data.get('version')}, expected {STATE_VERSION}")
        agents = tuple(
            AgentState(
                agent_id=int(a["agent_id"]),
                place_id=int(a["place_id"]),
                burden=float(a["burden"]),
                charged=float(a["charged"]),
                leader=None if a["leader"] is None else int(a["leader"]),
            )
            for a in data["agents"]
        )
        traffic = tuple(int(p) for p in data.get("traffic", ()))
        return cls(tick=int(data["tick"]), agents=agents, traffic=traffic)

    def to_json(self) -> str:
        return canonical_json(self.to_canonical())

    @classmethod
    def from_json(cls, text: str) -> "WorldState":
        return cls.from_canonical(json.loads(text))

    def fingerprint(self) -> str:
        """SHA-256 of the canonical JSON with burden and charged rounded to 9 decimals."""
        data = self.to_canonical()
        for a in data["agents"]:
            a["burden"] = round(a["burden"], FINGERPRINT_DECIMALS)
            a["charged"] = round(a["charged"], FINGERPRINT_DECIMALS)
        return hashlib.sha256(canonical_json(data).encode()).hexdigest()


def canonical_json(data: Any) -> str:
    """Sorted keys, no spaces; floats use repr, which round-trips exactly."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class WorldConfig:
    """Everything fixed for a run. Specs and destinations are parallel, in agent-id order.

    The router (a cache of distance fields) and the decoded personas are derived here once;
    the cache never changes a result. `distance_rule=False` turns the no-model distance rule
    off, leaving traffic as the only source of burden (the Stage 2 experiment's rule-off arm).
    `decision_mode="pipeline"` (Stage 3) still finds every stimulus but charges nothing for
    it: decisions do, through `core.step.resolve`. "none" is the Stage 2 behaviour.

    `traffic` holds the routines of traffic-only agents (decided 2026-11-06): they travel
    and take road space like everyone else, but have no persona, burden or decisions and
    are left out of the index. Their ids follow the last resident's (`traffic_ids`).
    """

    city: CityMap
    specs: tuple[AgentSpec, ...]
    destinations: tuple[Destinations, ...]
    disruptions: tuple[Disruption, ...] = ()
    seed: int = 0
    n_ticks: int = 120
    distance_rule: bool = True
    decision_mode: str = "none"
    traffic: tuple[Destinations, ...] = ()
    # The stimulus reach: wide for every run before 2026-11-20; run.py gives new runs near.
    reach: burden.Reach = burden.WIDE_REACH
    # How upset builds and the index scale: legacy for every run before 2026-12-01.
    tuning: burden.Tuning = burden.LEGACY_TUNING
    constants: tuple[tuple[str, float | int], ...] = field(default_factory=model_constants)
    personas: tuple[Persona, ...] = field(init=False, repr=False, compare=False)
    router: Router = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "specs", tuple(self.specs))
        object.__setattr__(self, "destinations", tuple(self.destinations))
        object.__setattr__(self, "traffic", tuple(self.traffic))
        disruptions = tuple(sorted(self.disruptions, key=lambda d: d.disruption_id))
        object.__setattr__(self, "disruptions", disruptions)
        ids = [s.agent_id for s in self.specs]
        if ids != sorted(set(ids)):
            raise ValueError("agent specs must be in ascending, unique agent-id order")
        if len(self.destinations) != len(self.specs):
            raise ValueError("one set of destinations per agent")
        disruption_ids = [d.disruption_id for d in disruptions]
        if len(set(disruption_ids)) != len(disruption_ids):
            raise ValueError("disruption ids must be unique")
        if self.n_ticks < 0:
            raise ValueError("n_ticks cannot be negative")
        if self.decision_mode not in DECISION_MODES:
            raise ValueError(f"decision_mode must be one of {DECISION_MODES}")
        object.__setattr__(self, "personas", tuple(decode(s.code) for s in self.specs))
        object.__setattr__(self, "router", Router(self.city))

    @property
    def traffic_ids(self) -> range:
        """The traffic-only agents' ids, after the last resident's."""
        first = self.specs[-1].agent_id + 1 if self.specs else 0
        return range(first, first + len(self.traffic))

    def anchors(self, index: int) -> tuple[int, int]:
        """Home and work building tiles of the agent at this position."""
        d = self.destinations[index]
        return self.city.places[d.home].building, self.city.places[d.work].building


def initial_state(cfg: WorldConfig, burdens: Sequence[float] | None = None) -> WorldState:
    """Tick 0: everyone at home (traffic-only agents too), burden 0 (or as given), nothing
    charged."""
    burdens = burdens if burdens is not None else [0.0] * len(cfg.specs)
    if len(burdens) != len(cfg.specs):
        raise ValueError("one burden per agent")
    return WorldState(
        0,
        tuple(
            AgentState(s.agent_id, d.home, float(b))
            for s, d, b in zip(cfg.specs, cfg.destinations, burdens, strict=True)
        ),
        tuple(d.home for d in cfg.traffic),
    )
