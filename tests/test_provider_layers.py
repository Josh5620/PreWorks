import ast
import sys
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "sandbox"
PROVIDER_FILES = sorted((PACKAGE / "providers").glob("*.py"))
ALLOWED_THIRD_PARTY = {"pydantic", "httpx"}
ALLOWED_SANDBOX = ("sandbox.domain", "sandbox.providers", "sandbox.settings")


def imports_of(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


@pytest.mark.parametrize("path", PROVIDER_FILES, ids=lambda p: p.name)
def test_providers_import_only_domain_settings_and_their_libraries(path):
    """Provider code imports the standard library, domain, settings, other provider modules,
    pydantic and httpx, and never core, the runner or the API."""
    for name in imports_of(ast.parse(path.read_text(encoding="utf-8"))):
        top = name.split(".")[0]
        if top == "sandbox":
            assert name.startswith(ALLOWED_SANDBOX), f"{path.name} imports {name}"
        else:
            assert top in sys.stdlib_module_names or top in ALLOWED_THIRD_PARTY, (
                f"{path.name} imports {name}"
            )


@pytest.mark.parametrize("layer", ["core", "domain"])
def test_core_and_domain_never_import_providers(layer):
    """Neither the pure core nor the domain imports a provider."""
    for path in sorted((PACKAGE / layer).glob("*.py")):
        for name in imports_of(ast.parse(path.read_text(encoding="utf-8"))):
            assert not name.startswith("sandbox.providers"), f"{layer}/{path.name}: {name}"
