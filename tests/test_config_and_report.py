"""Config validation and report rendering."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from dq_toolkit.config import ConfigError, parse_config
from dq_toolkit.report import render_html, summarise
from dq_toolkit.results import CheckResult, Status

BASE = Path(".")


def _config(checks: dict) -> dict:
    return {"sources": {"orders": "orders.csv"}, "checks": checks}


def test_valid_config_parses_checks_and_severity() -> None:
    config = parse_config(
        {**_config({"orders": [{"null_rate": {"column": "id", "severity": "warn"}}]}), "as_of": "2026-01-01T09:00:00"},
        BASE,
    )
    (spec,) = config.checks
    assert (spec.table, spec.name, spec.params, spec.severity) == ("orders", "null_rate", {"column": "id"}, "warn")
    assert config.as_of == datetime(2026, 1, 1, 9)


@pytest.mark.parametrize(
    ("checks", "expected_message"),
    [
        ({"orders": [{"not_a_check": {}}]}, "unknown check"),
        ({"orders": [{"null_rate": {}}]}, "missing required parameter"),
        ({"orders": [{"null_rate": {"column": "id", "colour": "red"}}]}, "unknown parameter"),
        ({"orders": [{"null_rate": {"column": "id", "severity": "fatal"}}]}, "severity must be"),
        ({"payments": [{"null_rate": {"column": "id"}}]}, "not listed under sources"),
    ],
)
def test_invalid_config_raises_helpful_error(checks: dict, expected_message: str) -> None:
    with pytest.raises(ConfigError, match=expected_message):
        parse_config(_config(checks), BASE)


def _result(passed: bool, severity: str = "error", message: str = "ok") -> CheckResult:
    return CheckResult("null_rate", "orders", "id", passed, 0.0, "<= 0", message, "SELECT 1", severity)


def test_warn_severity_turns_a_failure_into_a_warning() -> None:
    assert _result(passed=False, severity="warn").status is Status.WARN
    assert _result(passed=False).status is Status.FAIL


def test_summary_counts_each_status() -> None:
    summary = summarise([_result(True), _result(False), _result(False, "warn"), _result(True)])
    assert (summary.total, summary.passed, summary.failed, summary.warnings) == (4, 2, 1, 1)
    assert summary.pass_rate == 0.5


def test_html_report_shows_results_and_escapes_values() -> None:
    html = render_html([_result(False, message="<script>alert(1)</script>")], "Demo suite")
    assert "Demo suite" in html
    assert 'class="badge fail"' in html
    assert "<script>alert(1)</script>" not in html
