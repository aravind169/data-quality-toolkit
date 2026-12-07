"""Data quality checks, each expressed as one SQL query against DuckDB.

Every check takes a connection, the table under test and keyword-only
parameters (which map one-to-one to the YAML config), and returns a
``CheckResult`` that includes the SQL it ran.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import duckdb

from dq_toolkit.results import CheckResult
from dq_toolkit.sql import ident, ident_list, literal

Check = Callable[..., CheckResult]


def _fetch_one(con: duckdb.DuckDBPyConnection, sql: str) -> tuple:
    return con.execute(sql).fetchone()


def null_rate(
    con: duckdb.DuckDBPyConnection, table: str, *, column: str, max_null_rate: float = 0.0
) -> CheckResult:
    """Share of rows where ``column`` is null must not exceed ``max_null_rate`` (0-1)."""
    sql = (
        f"SELECT COUNT(*) AS total_rows,\n"
        f"       COUNT(*) FILTER (WHERE {ident(column)} IS NULL) AS null_rows\n"
        f"FROM {ident(table)}"
    )
    total, nulls = _fetch_one(con, sql)
    rate = nulls / total if total else 0.0
    return CheckResult(
        check="null_rate",
        table=table,
        target=column,
        passed=rate <= max_null_rate,
        metric=round(rate, 4),
        threshold=f"<= {max_null_rate:.2%}",
        message=f"{nulls:,} of {total:,} rows are null ({rate:.2%})",
        sql=sql,
    )


def duplicates(
    con: duckdb.DuckDBPyConnection, table: str, *, columns: list[str], max_duplicates: int = 0
) -> CheckResult:
    """Rows sharing the same ``columns`` values (beyond the first) must not exceed ``max_duplicates``."""
    sql = (
        f"SELECT COUNT(*) AS duplicated_keys, COALESCE(SUM(n - 1), 0) AS extra_rows\n"
        f"FROM (SELECT {ident_list(columns)}, COUNT(*) AS n\n"
        f"      FROM {ident(table)}\n"
        f"      GROUP BY ALL HAVING COUNT(*) > 1)"
    )
    keys, extra = _fetch_one(con, sql)
    return CheckResult(
        check="duplicates",
        table=table,
        target=", ".join(columns),
        passed=extra <= max_duplicates,
        metric=int(extra),
        threshold=f"<= {max_duplicates}",
        message=f"{keys:,} key values appear more than once ({extra:,} extra rows)",
        sql=sql,
    )


def referential_integrity(
    con: duckdb.DuckDBPyConnection, table: str, *, column: str, to_table: str, to_column: str
) -> CheckResult:
    """Every non-null ``column`` value must exist in ``to_table.to_column`` (no orphans)."""
    sql = (
        f"SELECT COUNT(*) AS orphan_rows\n"
        f"FROM {ident(table)} AS child\n"
        f"WHERE child.{ident(column)} IS NOT NULL\n"
        f"  AND NOT EXISTS (SELECT 1 FROM {ident(to_table)} AS parent\n"
        f"                  WHERE parent.{ident(to_column)} = child.{ident(column)})"
    )
    (orphans,) = _fetch_one(con, sql)
    return CheckResult(
        check="referential_integrity",
        table=table,
        target=f"{column} -> {to_table}.{to_column}",
        passed=orphans == 0,
        metric=int(orphans),
        threshold="= 0",
        message=f"{orphans:,} rows reference a missing {to_table}.{to_column}",
        sql=sql,
    )


def accepted_values(
    con: duckdb.DuckDBPyConnection, table: str, *, column: str, values: list[str]
) -> CheckResult:
    """Every non-null ``column`` value must be one of ``values``."""
    allowed = ", ".join(literal(v) for v in values)
    sql = (
        f"SELECT CAST({ident(column)} AS VARCHAR) AS value, COUNT(*) AS n\n"
        f"FROM {ident(table)}\n"
        f"WHERE {ident(column)} IS NOT NULL\n"
        f"  AND CAST({ident(column)} AS VARCHAR) NOT IN ({allowed})\n"
        f"GROUP BY 1 ORDER BY n DESC"
    )
    invalid = con.execute(sql).fetchall()
    bad_rows = sum(n for _, n in invalid)
    examples = ", ".join(repr(value) for value, _ in invalid[:5])
    return CheckResult(
        check="accepted_values",
        table=table,
        target=column,
        passed=bad_rows == 0,
        metric=int(bad_rows),
        threshold=f"in {{{', '.join(values)}}}",
        message=f"{bad_rows:,} rows have unexpected values" + (f": {examples}" if examples else ""),
        sql=sql,
    )


def freshness(
    con: duckdb.DuckDBPyConnection, table: str, *, column: str, max_age_hours: float, as_of: datetime
) -> CheckResult:
    """The newest ``column`` timestamp must be no older than ``max_age_hours`` at ``as_of``."""
    sql = f"SELECT MAX(CAST({ident(column)} AS TIMESTAMP)) AS latest FROM {ident(table)}"
    (latest,) = _fetch_one(con, sql)
    if latest is None:
        age_hours = float("inf")
        message = "table has no timestamps"
    else:
        age_hours = (as_of - latest).total_seconds() / 3600
        message = f"latest {column} is {latest:%Y-%m-%d %H:%M}, {age_hours:,.1f} hours before {as_of:%Y-%m-%d %H:%M}"
    return CheckResult(
        check="freshness",
        table=table,
        target=column,
        passed=age_hours <= max_age_hours,
        metric=round(age_hours, 1),
        threshold=f"<= {max_age_hours:g} h",
        message=message,
        sql=sql,
    )


def row_count_match(
    con: duckdb.DuckDBPyConnection, table: str, *, compare_to: str, tolerance_pct: float = 0.0
) -> CheckResult:
    """Row counts of ``table`` and ``compare_to`` must differ by at most ``tolerance_pct`` percent."""
    sql = (
        f"SELECT (SELECT COUNT(*) FROM {ident(table)}) AS target_rows,\n"
        f"       (SELECT COUNT(*) FROM {ident(compare_to)}) AS source_rows"
    )
    target_rows, source_rows = _fetch_one(con, sql)
    diff_pct = abs(target_rows - source_rows) / source_rows * 100 if source_rows else 0.0
    return CheckResult(
        check="row_count_match",
        table=table,
        target=f"vs {compare_to}",
        passed=diff_pct <= tolerance_pct,
        metric=round(diff_pct, 3),
        threshold=f"<= {tolerance_pct:g}% difference",
        message=f"{table}: {target_rows:,} rows, {compare_to}: {source_rows:,} rows ({target_rows - source_rows:+,})",
        sql=sql,
    )


def sum_match(
    con: duckdb.DuckDBPyConnection,
    table: str,
    *,
    column: str,
    compare_to: str,
    compare_column: str,
    tolerance: float = 0.01,
) -> CheckResult:
    """``SUM(column)`` must match ``SUM(compare_to.compare_column)`` within an absolute ``tolerance``."""
    sql = (
        f"SELECT (SELECT COALESCE(SUM({ident(column)}), 0) FROM {ident(table)}) AS target_sum,\n"
        f"       (SELECT COALESCE(SUM({ident(compare_column)}), 0) FROM {ident(compare_to)}) AS source_sum"
    )
    target_sum, source_sum = (float(v) for v in _fetch_one(con, sql))
    diff = target_sum - source_sum
    return CheckResult(
        check="sum_match",
        table=table,
        target=f"{column} vs {compare_to}.{compare_column}",
        passed=abs(diff) <= tolerance,
        metric=round(diff, 2),
        threshold=f"|difference| <= {tolerance:g}",
        message=f"{table}: {target_sum:,.2f}, {compare_to}: {source_sum:,.2f} (difference {diff:+,.2f})",
        sql=sql,
    )


def custom_sql(
    con: duckdb.DuckDBPyConnection, table: str, *, name: str, sql: str, max_failing_rows: int = 0
) -> CheckResult:
    """A business rule written as SQL that returns the number of failing rows."""
    (failing,) = _fetch_one(con, sql)
    return CheckResult(
        check="custom_sql",
        table=table,
        target=name,
        passed=failing <= max_failing_rows,
        metric=int(failing),
        threshold=f"<= {max_failing_rows}",
        message=f"{failing:,} rows break the rule '{name}'",
        sql=sql.strip(),
    )


CHECKS: dict[str, Check] = {
    "null_rate": null_rate,
    "duplicates": duplicates,
    "referential_integrity": referential_integrity,
    "accepted_values": accepted_values,
    "freshness": freshness,
    "row_count_match": row_count_match,
    "sum_match": sum_match,
    "custom_sql": custom_sql,
}
