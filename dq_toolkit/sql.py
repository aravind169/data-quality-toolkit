"""Helpers for building SQL safely from configuration values."""

from __future__ import annotations

from collections.abc import Iterable


def ident(name: str) -> str:
    """Quote an identifier (table or column name) for DuckDB."""
    return '"' + name.replace('"', '""') + '"'


def literal(value: object) -> str:
    """Render a Python value as a SQL string literal."""
    return "'" + str(value).replace("'", "''") + "'"


def ident_list(names: Iterable[str]) -> str:
    """Comma-separated, quoted identifiers."""
    return ", ".join(ident(name) for name in names)
