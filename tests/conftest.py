"""Record every test case's inputs, purpose and result, for the report's unit-test tables.

Each run writes `reports/test-cases.json`: one entry per test with its id, its docstring
(what it checks and the expected result), its inputs, its expected output and its outcome.
Mark a parametrized test with `@pytest.mark.expected("name", ...)` to file those parameters
under expected output instead of inputs.
"""

import json
from pathlib import Path

import pytest

REPORT_PATH = Path(__file__).resolve().parents[1] / "reports" / "test-cases.json"
_cases: list[dict] = []


def _jsonable(value):
    try:
        json.dumps(value)
        return value
    except TypeError:
        return repr(value)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        doc = (item.function.__doc__ or "").strip()
        params = getattr(getattr(item, "callspec", None), "params", {})
        marker = item.get_closest_marker("expected")
        expected_names = set(marker.args) if marker else set()
        _cases.append(
            {
                "id": item.nodeid,
                "checks": doc,
                "inputs": {k: _jsonable(v) for k, v in params.items() if k not in expected_names},
                "expected": {k: _jsonable(v) for k, v in params.items() if k in expected_names},
                "outcome": report.outcome,
            }
        )


def pytest_sessionfinish(session, exitstatus):
    if _cases:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(json.dumps(_cases, indent=2), encoding="utf-8")
