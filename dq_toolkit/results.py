"""The result object every check returns."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Status(str, Enum):
    """Outcome of a check, as shown in the report."""

    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"


@dataclass(frozen=True)
class CheckResult:
    """What a check found, plus the SQL it ran so a failure can be reproduced."""

    check: str
    table: str
    target: str
    passed: bool
    metric: float
    threshold: str
    message: str
    sql: str
    severity: str = "error"

    @property
    def status(self) -> Status:
        """A failed check with ``severity: warn`` is reported as a warning, not a failure."""
        if self.passed:
            return Status.PASS
        return Status.WARN if self.severity == "warn" else Status.FAIL
