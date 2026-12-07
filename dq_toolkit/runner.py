"""Load sources into DuckDB and execute a configured suite of checks."""

from __future__ import annotations

import inspect
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import duckdb

from dq_toolkit.checks import CHECKS
from dq_toolkit.config import CheckSpec, SuiteConfig
from dq_toolkit.results import CheckResult
from dq_toolkit.sql import ident, literal


def load_sources(con: duckdb.DuckDBPyConnection, sources: dict[str, Path]) -> None:
    """Create one DuckDB table per CSV source, with column types auto-detected."""
    for table, path in sources.items():
        if not path.exists():
            raise FileNotFoundError(f"source '{table}' not found at {path}")
        con.execute(
            f"CREATE OR REPLACE TABLE {ident(table)} AS "
            f"SELECT * FROM read_csv({literal(path.as_posix())}, header = true)"
        )


def run_check(con: duckdb.DuckDBPyConnection, spec: CheckSpec, as_of: datetime) -> CheckResult:
    """Run one check, passing the reference time only to checks that need it."""
    check = CHECKS[spec.name]
    params = dict(spec.params)
    if "as_of" in inspect.signature(check).parameters:
        params["as_of"] = as_of
    return replace(check(con, spec.table, **params), severity=spec.severity)


def run_suite(config: SuiteConfig, con: duckdb.DuckDBPyConnection | None = None) -> list[CheckResult]:
    """Run every check in the suite and return results in config order."""
    con = con or duckdb.connect()
    load_sources(con, config.sources)
    as_of = config.as_of or datetime.now()
    return [run_check(con, spec, as_of) for spec in config.checks]
