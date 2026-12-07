"""Load and validate a YAML check suite.

Example::

    name: Sales mart
    as_of: 2026-01-01T09:00:00        # optional, defaults to now (used by freshness)
    sources:
      orders: data/orders.csv          # paths are relative to this file
    checks:
      orders:
        - null_rate: {column: customer_id, max_null_rate: 0.01, severity: warn}
        - duplicates: {columns: [order_id]}
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from dq_toolkit.checks import CHECKS

SEVERITIES = ("error", "warn")
# Parameters supplied by the runner, not by the YAML author.
RUNNER_PARAMS = {"con", "table", "as_of"}


class ConfigError(ValueError):
    """Raised when the YAML suite is invalid. The message says exactly what to fix."""


@dataclass(frozen=True)
class CheckSpec:
    """One configured check against one table."""

    table: str
    name: str
    params: dict[str, Any] = field(default_factory=dict)
    severity: str = "error"


@dataclass(frozen=True)
class SuiteConfig:
    """A complete suite: where the data is, and what to check."""

    name: str
    sources: dict[str, Path]
    checks: list[CheckSpec]
    as_of: datetime | None = None


def validate_params(check_name: str, table: str, params: dict[str, Any]) -> None:
    """Fail early, with a clear message, on unknown or missing check parameters."""
    signature = inspect.signature(CHECKS[check_name])
    allowed = {name for name in signature.parameters if name not in RUNNER_PARAMS}
    required = {
        name
        for name, param in signature.parameters.items()
        if name not in RUNNER_PARAMS and param.default is inspect.Parameter.empty
    }
    if unknown := set(params) - allowed:
        raise ConfigError(f"{table}.{check_name}: unknown parameter(s) {sorted(unknown)}; allowed: {sorted(allowed)}")
    if missing := required - set(params):
        raise ConfigError(f"{table}.{check_name}: missing required parameter(s) {sorted(missing)}")


def parse_check(table: str, entry: Any) -> CheckSpec:
    """Parse one ``- check_name: {params}`` list item."""
    if not isinstance(entry, dict) or len(entry) != 1:
        raise ConfigError(f"{table}: each check must be a single mapping like '- null_rate: {{column: id}}'")
    ((name, params),) = entry.items()
    if name not in CHECKS:
        raise ConfigError(f"{table}: unknown check '{name}'; available: {sorted(CHECKS)}")
    params = dict(params or {})
    severity = params.pop("severity", "error")
    if severity not in SEVERITIES:
        raise ConfigError(f"{table}.{name}: severity must be one of {SEVERITIES}, got '{severity}'")
    validate_params(name, table, params)
    return CheckSpec(table=table, name=name, params=params, severity=severity)


def parse_config(raw: dict[str, Any], base_dir: Path) -> SuiteConfig:
    """Build a ``SuiteConfig`` from parsed YAML. Source paths resolve against ``base_dir``."""
    if not isinstance(raw, dict) or "sources" not in raw:
        raise ConfigError("config must contain a 'sources' mapping of table name -> CSV path")
    sources = {table: (base_dir / path).resolve() for table, path in raw["sources"].items()}
    checks: list[CheckSpec] = []
    for table, entries in (raw.get("checks") or {}).items():
        if table not in sources:
            raise ConfigError(f"checks reference table '{table}', which is not listed under sources")
        checks.extend(parse_check(table, entry) for entry in entries)
    as_of = raw.get("as_of")
    if isinstance(as_of, str):
        as_of = datetime.fromisoformat(as_of)
    return SuiteConfig(name=raw.get("name", "Data quality suite"), sources=sources, checks=checks, as_of=as_of)


def load_config(path: Path) -> SuiteConfig:
    """Read and validate a YAML suite file."""
    with path.open(encoding="utf-8") as handle:
        return parse_config(yaml.safe_load(handle), base_dir=path.parent)
