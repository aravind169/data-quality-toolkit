"""data-quality-toolkit: YAML-configured, SQL-based data quality checks with an HTML report."""

from dq_toolkit.config import ConfigError, load_config
from dq_toolkit.report import write_report
from dq_toolkit.results import CheckResult, Status
from dq_toolkit.runner import run_suite

__all__ = ["CheckResult", "ConfigError", "Status", "load_config", "run_suite", "write_report"]
