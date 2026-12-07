"""Render check results as a self-contained HTML report."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, PackageLoader

from dq_toolkit.results import CheckResult, Status


@dataclass(frozen=True)
class Summary:
    """Headline numbers for the top of the report."""

    total: int
    passed: int
    failed: int
    warnings: int

    @property
    def pass_rate(self) -> float:
        return self.passed / self.total if self.total else 1.0


def summarise(results: list[CheckResult]) -> Summary:
    """Count results by status."""
    counts = Counter(result.status for result in results)
    return Summary(
        total=len(results),
        passed=counts[Status.PASS],
        failed=counts[Status.FAIL],
        warnings=counts[Status.WARN],
    )


def render_html(results: list[CheckResult], suite_name: str, generated_at: datetime | None = None) -> str:
    """Return the report as an HTML string (no external assets)."""
    env = Environment(loader=PackageLoader("dq_toolkit", "templates"), autoescape=True)
    template = env.get_template("report.html.j2")
    tables = list(dict.fromkeys(result.table for result in results))  # config order
    return template.render(
        suite_name=suite_name,
        generated_at=(generated_at or datetime.now()).strftime("%Y-%m-%d %H:%M"),
        summary=summarise(results),
        tables=tables,
        results=results,
    )


def write_report(results: list[CheckResult], suite_name: str, path: Path) -> Path:
    """Write the HTML report to ``path``, creating folders as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(results, suite_name), encoding="utf-8")
    return path
