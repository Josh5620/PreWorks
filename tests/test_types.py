import importlib.util
from pathlib import Path

import pytest
from pydantic import ValidationError

from sandbox.api.schemas import FrameStep, RunFixture

ROOT = Path(__file__).resolve().parents[1]
TYPES_FILE = ROOT / "frontend" / "src" / "generated" / "types.ts"
FIXTURE_FILE = ROOT / "frontend" / "src" / "fixtures" / "run-fixture.json"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen_types = load_script("gen_types")
record_fixture = load_script("record_fixture")


def read_lf(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def test_generated_types_are_up_to_date():
    """frontend/src/generated/types.ts equals what gen_types.py generates now from the API
    models; a stale file fails (fix: python scripts/gen_types.py)."""
    assert read_lf(TYPES_FILE) == gen_types.render()


def test_generated_types_are_deterministic():
    """Two renders give the same text, with LF line endings and no date."""
    first, second = gen_types.render(), gen_types.render()
    assert first == second
    assert "\r" not in first


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        ({"type": "integer"}, "number"),
        ({"type": "number"}, "number"),
        ({"type": "string"}, "string"),
        ({"type": "boolean"}, "boolean"),
        ({"anyOf": [{"type": "integer"}, {"type": "null"}]}, "number | null"),
        ({"enum": ["a", "b"], "type": "string"}, '"a" | "b"'),
        ({"const": "x"}, '"x"'),
        ({"$ref": "#/$defs/Thing"}, "Thing"),
        ({"type": "array", "items": {"type": "integer"}}, "number[]"),
        (
            {"type": "array", "items": {"anyOf": [{"$ref": "#/$defs/A"}, {"$ref": "#/$defs/B"}]}},
            "(A | B)[]",
        ),
        ({"type": "object", "additionalProperties": True}, "Record<string, unknown>"),
        (
            {"type": "array", "prefixItems": [{"type": "integer"}, {"type": "number"}]},
            "[number, number]",
        ),
    ],
)
def test_converter_maps_supported_schema_nodes(schema, expected):
    """Each JSON Schema node of the supported subset becomes the matching TypeScript type."""
    assert gen_types.ts_type(schema) == expected


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "object", "additionalProperties": {"type": "integer"}},
        {"$ref": "other.json#/A"},
        {"type": "array", "prefixItems": [{"type": "integer"}], "items": {"type": "integer"}},
    ],
)
def test_converter_rejects_unsupported_schema_nodes(schema):
    """A node outside the supported subset raises SchemaError instead of guessing."""
    with pytest.raises(gen_types.SchemaError):
        gen_types.ts_type(schema)


def test_fixture_validates_against_the_models():
    """The committed fixture parses as a RunFixture: summary, index series and two frames of
    60 steps with one position and one heading per agent."""
    fixture = RunFixture.model_validate_json(FIXTURE_FILE.read_text(encoding="utf-8"))
    assert fixture.summary.status == "complete"
    assert len(fixture.frames) == 2
    for frame in fixture.frames:
        assert len(frame.agent_ids) == fixture.summary.n_agents
        assert len(frame.steps) == 60
        for step in frame.steps:
            assert len(step.positions) == len(step.headings) == len(frame.agent_ids)
            for position, heading in zip(step.positions, step.headings, strict=True):
                assert (heading is None) == hasattr(position, "place")
    ticks = {p.tick for p in fixture.index_series}
    assert ticks == set(range(fixture.summary.n_ticks))


def test_fixture_is_small():
    """The fixture stays under 200 KB so the frontend can import it."""
    assert FIXTURE_FILE.stat().st_size < 200_000


def test_fixture_is_up_to_date():
    """Re-recording the fixture through core.step gives the committed file byte for byte
    (fix: python scripts/record_fixture.py)."""
    assert read_lf(FIXTURE_FILE) == record_fixture.dumps(record_fixture.record())


@pytest.mark.parametrize(
    "step",
    [
        {"step": 0, "positions": [{"road": 1, "place": 2}], "headings": [None]},
        {"step": 0, "positions": [{"road": 1}], "headings": [4]},
        {"step": 0, "positions": [{"tile": 1}], "headings": [0]},
    ],
)
def test_frame_step_rejects_bad_positions_and_headings(step):
    """A position naming both a road and a place, an unknown key, or a heading outside 0-3
    fails validation."""
    with pytest.raises(ValidationError):
        FrameStep.model_validate(step)
