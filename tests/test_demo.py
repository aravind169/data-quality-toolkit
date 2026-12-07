"""End to end: the demo suite must catch exactly the issues injected into the dirty data."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from demo.generate_dirty_data import INJECTED, generate
from dq_toolkit.__main__ import main
from dq_toolkit.config import load_config
from dq_toolkit.results import CheckResult, Status
from dq_toolkit.runner import run_suite

DEMO_DIR = Path(__file__).resolve().parent.parent / "demo"


@pytest.fixture(scope="module")
def suite_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of the demo config next to freshly generated dirty data."""
    workdir = tmp_path_factory.mktemp("demo")
    generate(workdir / "data")
    shutil.copy(DEMO_DIR / "dq_config.yml", workdir / "dq_config.yml")
    return workdir / "dq_config.yml"


@pytest.fixture(scope="module")
def results(suite_path: Path) -> dict[tuple[str, str, str], CheckResult]:
    return {(r.table, r.check, r.target): r for r in run_suite(load_config(suite_path))}


def test_demo_finds_each_injected_issue_with_exact_counts(results: dict) -> None:
    assert results[("customers", "duplicates", "customer_id")].metric == INJECTED["customer_duplicate_ids"]
    assert results[("customers", "accepted_values", "state")].metric == INJECTED["customer_invalid_states"]
    assert (
        results[("orders", "referential_integrity", "customer_id -> customers.customer_id")].metric
        == INJECTED["order_orphan_customers"]
    )
    assert results[("orders", "accepted_values", "status")].metric == INJECTED["order_invalid_statuses"]
    assert results[("orders", "custom_sql", "order_total must not be negative")].metric == INJECTED[
        "order_negative_totals"
    ]


def test_demo_reconciliation_detects_load_gaps(results: dict) -> None:
    row_count = results[("fact_orders", "row_count_match", "vs orders")]
    assert "(-15)" in row_count.message and INJECTED["fact_missing_rows"] == 15
    assert results[("fact_orders", "sum_match", "net_amount vs orders.order_total")].status is Status.FAIL


def test_demo_clean_columns_pass_and_email_nulls_only_warn(results: dict) -> None:
    assert results[("orders", "duplicates", "order_id")].status is Status.PASS
    assert results[("customers", "accepted_values", "segment")].status is Status.PASS
    assert results[("customers", "null_rate", "email")].status is Status.WARN
    assert results[("orders", "freshness", "loaded_at")].metric == 75.0


def test_cli_writes_report_and_gates_on_failures(suite_path: Path, tmp_path: Path) -> None:
    report = tmp_path / "report.html"
    assert main(["--config", str(suite_path), "--output", str(report)]) == 0
    assert report.exists() and "Data Quality Report" in report.read_text(encoding="utf-8")
    assert main(["--config", str(suite_path), "--output", str(report), "--fail-on-error"]) == 1
