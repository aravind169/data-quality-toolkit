"""Unit tests: every check is exercised on a tiny in-memory table, for a pass and a fail case."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime

import duckdb
import pytest

from dq_toolkit import checks


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    connection = duckdb.connect()
    connection.execute("""
        CREATE TABLE customers AS SELECT * FROM (VALUES
            ('C1', 'a@example.com', 'SA'),
            ('C2', NULL,            'VIC'),
            ('C3', 'c@example.com', 'Vic'),
            ('C3', 'c@example.com', 'NSW')
        ) AS t(customer_id, email, state);

        CREATE TABLE orders AS SELECT * FROM (VALUES
            ('O1', 'C1', 100.00, TIMESTAMP '2026-01-01 06:00'),
            ('O2', 'C2',  50.50, TIMESTAMP '2026-01-01 07:00'),
            ('O3', 'C9',  20.00, TIMESTAMP '2025-12-31 23:00'),
            ('O4', NULL,  -5.00, TIMESTAMP '2025-12-31 22:00')
        ) AS t(order_id, customer_id, order_total, loaded_at);

        CREATE TABLE fact_orders AS SELECT * FROM (VALUES
            ('O1', 100.00), ('O2', 50.50), ('O3', 20.00), ('O4', -5.00)
        ) AS t(order_id, net_amount);

        CREATE TABLE fact_orders_short AS SELECT * FROM fact_orders WHERE order_id <> 'O4';
    """)
    yield connection
    connection.close()


# null_rate -----------------------------------------------------------------------


def test_null_rate_passes_when_column_is_complete(con: duckdb.DuckDBPyConnection) -> None:
    assert checks.null_rate(con, "customers", column="customer_id").passed


def test_null_rate_fails_above_threshold_and_reports_rate(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.null_rate(con, "customers", column="email", max_null_rate=0.10)
    assert not result.passed
    assert result.metric == 0.25


def test_null_rate_respects_a_tolerant_threshold(con: duckdb.DuckDBPyConnection) -> None:
    assert checks.null_rate(con, "customers", column="email", max_null_rate=0.25).passed


# duplicates ----------------------------------------------------------------------


def test_duplicates_passes_on_unique_key(con: duckdb.DuckDBPyConnection) -> None:
    assert checks.duplicates(con, "orders", columns=["order_id"]).passed


def test_duplicates_counts_extra_rows(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.duplicates(con, "customers", columns=["customer_id"])
    assert not result.passed
    assert result.metric == 1


def test_duplicates_supports_composite_keys(con: duckdb.DuckDBPyConnection) -> None:
    assert checks.duplicates(con, "customers", columns=["customer_id", "state"]).passed


# referential_integrity -----------------------------------------------------------


def test_referential_integrity_finds_orphans_and_ignores_nulls(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.referential_integrity(
        con, "orders", column="customer_id", to_table="customers", to_column="customer_id"
    )
    assert not result.passed
    assert result.metric == 1  # only C9; the NULL customer_id is a null_rate concern


def test_referential_integrity_passes_when_all_parents_exist(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.referential_integrity(
        con, "fact_orders", column="order_id", to_table="orders", to_column="order_id"
    )
    assert result.passed


# accepted_values -----------------------------------------------------------------


def test_accepted_values_fails_and_lists_bad_values(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.accepted_values(con, "customers", column="state", values=["NSW", "VIC", "SA"])
    assert not result.passed
    assert result.metric == 1
    assert "'Vic'" in result.message


def test_accepted_values_passes_when_all_values_allowed(con: duckdb.DuckDBPyConnection) -> None:
    assert checks.accepted_values(con, "customers", column="state", values=["NSW", "VIC", "Vic", "SA"]).passed


def test_accepted_values_escapes_quotes_in_values(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.accepted_values(con, "customers", column="state", values=["O'Brien"])
    assert not result.passed  # the query ran instead of breaking on the apostrophe


# freshness -----------------------------------------------------------------------


def test_freshness_passes_for_recent_load(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.freshness(con, "orders", column="loaded_at", max_age_hours=6, as_of=datetime(2026, 1, 1, 9))
    assert result.passed
    assert result.metric == 2.0


def test_freshness_fails_for_stale_load(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.freshness(con, "orders", column="loaded_at", max_age_hours=24, as_of=datetime(2026, 1, 3, 9))
    assert not result.passed
    assert result.metric == 50.0


# row_count_match -----------------------------------------------------------------


def test_row_count_match_passes_for_identical_counts(con: duckdb.DuckDBPyConnection) -> None:
    assert checks.row_count_match(con, "fact_orders", compare_to="orders").passed


def test_row_count_match_fails_outside_tolerance(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.row_count_match(con, "fact_orders_short", compare_to="orders", tolerance_pct=10)
    assert not result.passed
    assert result.metric == 25.0
    assert checks.row_count_match(con, "fact_orders_short", compare_to="orders", tolerance_pct=25).passed


# sum_match -----------------------------------------------------------------------


def test_sum_match_passes_when_totals_agree(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.sum_match(
        con, "fact_orders", column="net_amount", compare_to="orders", compare_column="order_total"
    )
    assert result.passed
    assert result.metric == 0


def test_sum_match_fails_and_reports_signed_difference(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.sum_match(
        con, "fact_orders_short", column="net_amount", compare_to="orders", compare_column="order_total"
    )
    assert not result.passed
    assert result.metric == 5.0  # the missing O4 row was -5.00


# custom_sql ----------------------------------------------------------------------


def test_custom_sql_counts_rows_breaking_a_rule(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.custom_sql(
        con, "orders", name="no negative totals", sql="SELECT COUNT(*) FROM orders WHERE order_total < 0"
    )
    assert not result.passed
    assert result.metric == 1


def test_every_result_carries_runnable_sql(con: duckdb.DuckDBPyConnection) -> None:
    result = checks.duplicates(con, "customers", columns=["customer_id"])
    assert con.execute(result.sql).fetchone() == (1, 1)
