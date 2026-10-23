import ast
import sys
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "sandbox"
FORBIDDEN_MODULES = {
    "os", "io", "pathlib", "shutil", "glob", "tempfile", "socket", "sqlite3", "time",
    "datetime", "urllib", "http", "subprocess", "threading", "asyncio", "secrets", "uuid",
}  # fmt: skip
CORE_FILES = sorted((PACKAGE / "core").glob("*.py"))


def imports_of(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


@pytest.mark.parametrize("path", CORE_FILES, ids=lambda p: p.name)
def test_core_imports_only_pure_modules(path):
    """Core code imports only the standard library, domain and other core modules, and none
    of the file, clock, network, process or entropy modules."""
    for name in imports_of(ast.parse(path.read_text(encoding="utf-8"))):
        top = name.split(".")[0]
        if top == "sandbox":
            assert name.startswith(("sandbox.domain", "sandbox.core")), f"{path.name}: {name}"
        else:
            assert top in sys.stdlib_module_names, f"{path.name} imports {name}"
            assert top not in FORBIDDEN_MODULES, f"{path.name} imports {name}"


@pytest.mark.parametrize("path", CORE_FILES, ids=lambda p: p.name)
def test_core_makes_no_io_or_unseeded_random_calls(path):
    """Core code never calls open(), input() or print(), and never calls the shared random
    module directly; randomness comes from named seeded streams."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            assert func.id not in {"open", "input", "print"}, f"{path.name} calls {func.id}()"
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            if func.value.id == "random":
                assert func.attr == "Random", f"{path.name} calls random.{func.attr}()"
