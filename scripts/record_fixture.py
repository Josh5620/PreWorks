"""Record a short no-model run as the viewer's fixture.

generate_map(1); 40 agents from the synthetic respondent table, seed 1; 8 ticks through
core.step; one roadblock (severity 0.8) at (20, 15) from tick 1 for 6 ticks. Writes the run
summary, the index series and the movement frames of the first two day ticks with the
roadblock active to frontend/src/fixtures/run-fixture.json, validated by the API models.

Usage: python scripts/record_fixture.py
"""

import hashlib
import json
from pathlib import Path

from sandbox import __version__
from sandbox.api.schemas import (
    DisruptionSummary,
    FrameStep,
    IndexPoint,
    MovementFrame,
    PlacePosition,
    RoadPosition,
    RunFixture,
    RunSummary,
)
from sandbox.core.state import WorldConfig, canonical_json, initial_state
from sandbox.core.step import TickOutput, step
from sandbox.core.traffic import NO_HEADING, place_at
from sandbox.domain.citymap import generate_map
from sandbox.domain.disruptions import Disruption, DisruptionType, validate_placement
from sandbox.domain.population import sample_population
from sandbox.domain.routine import Phase, assign_destinations, phase_of
from sandbox.tables import load_respondents

MAP_SEED = 1
SEED = 1
AGENTS = 40
TICKS = 8
FRAME_TICKS = 2
BLOCK_XY = (20, 15)
OUTPUT = Path(__file__).resolve().parents[1] / "frontend" / "src" / "fixtures" / "run-fixture.json"


def build_config() -> WorldConfig:
    city = generate_map(MAP_SEED)
    specs = sample_population(load_respondents(), AGENTS, SEED)
    dests = assign_destinations(city, specs, SEED)
    block = Disruption(0, DisruptionType.ROADBLOCK, 0.8, 1, 6, (city.tile(*BLOCK_XY),))
    validate_placement(city, block)
    return WorldConfig(city, specs, dests, (block,), seed=SEED, n_ticks=TICKS)


def frame(cfg: WorldConfig, out: TickOutput) -> MovementFrame:
    """A day tick's positions and headings from step()'s output; a heading is null inside."""
    steps = []
    for k, (row, heading_row) in enumerate(zip(out.positions, out.headings, strict=True)):
        positions, headings = [], []
        for code, heading in zip(row, heading_row, strict=True):
            place = place_at(code)
            positions.append(
                RoadPosition(road=code) if place is None else PlacePosition(place=place)
            )
            headings.append(heading if place is None and heading != NO_HEADING else None)
        steps.append(FrameStep(step=k, positions=positions, headings=headings))
    return MovementFrame(tick=out.tick, agent_ids=[s.agent_id for s in cfg.specs], steps=steps)


def config_hash(cfg: WorldConfig) -> str:
    """A hash of this fixture's setup (not the runner's config record)."""
    setup = {
        "map_seed": MAP_SEED,
        "seed": cfg.seed,
        "n_ticks": cfg.n_ticks,
        "agents": [[s.agent_id, s.code, s.zone] for s in cfg.specs],
        "disruptions": [
            [d.disruption_id, d.kind.value, d.severity, d.start_tick, d.duration, list(d.tiles)]
            for d in cfg.disruptions
        ],
        "constants": [list(c) for c in cfg.constants],
    }
    return hashlib.sha256(canonical_json(setup).encode()).hexdigest()


def record() -> RunFixture:
    cfg = build_config()
    state = initial_state(cfg)
    index: list[IndexPoint] = []
    frames: list[MovementFrame] = []
    for _ in range(cfg.n_ticks):
        disrupted = any(d.active_at(state.tick) for d in cfg.disruptions)
        want_frame = disrupted and phase_of(state.tick) != Phase.NIGHT and len(frames) < FRAME_TICKS
        state, out = step(cfg, state)
        index.extend(IndexPoint(tick=out.tick, scope=v.scope, value=v.value) for v in out.index)
        if want_frame:
            frames.append(frame(cfg, out))
    if len(frames) != FRAME_TICKS:
        raise RuntimeError(f"recorded {len(frames)} frames, expected {FRAME_TICKS}")
    summary = RunSummary(
        run_id="fixture-seed1",
        status="complete",
        failure_reason=None,
        seed=cfg.seed,
        map_seed=MAP_SEED,
        map_fingerprint=cfg.city.fingerprint(),
        map_width=cfg.city.width,
        map_height=cfg.city.height,
        code_version=__version__,
        config_hash=config_hash(cfg),
        n_agents=len(cfg.specs),
        n_ticks=cfg.n_ticks,
        last_tick=state.tick - 1,
        final_fingerprint=state.fingerprint(),
        created_at=None,
        disruptions=[
            DisruptionSummary(
                disruption_id=d.disruption_id,
                kind=d.kind.value,
                severity=d.severity,
                start_tick=d.start_tick,
                duration=d.duration,
                tiles=list(d.tiles),
                place_id=d.place_id,
            )
            for d in cfg.disruptions
        ],
    )
    return RunFixture(summary=summary, index_series=index, frames=frames)


def dumps(fixture: RunFixture) -> str:
    """Compact, key-ordered JSON with a trailing newline."""
    return json.dumps(fixture.model_dump(mode="json"), separators=(",", ":")) + "\n"


def main() -> None:
    text = dumps(record())
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(text.encode("utf-8"))
    print(f"wrote {OUTPUT} ({len(text.encode('utf-8')):,} bytes)")


if __name__ == "__main__":
    main()
