import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TYPES_FILE = ROOT / "frontend" / "src" / "generated" / "types.ts"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen_types = load_script("gen_types")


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
