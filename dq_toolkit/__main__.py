"""Command line: ``python -m dq_toolkit --config suite.yml --output report.html``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dq_toolkit.config import load_config
from dq_toolkit.report import summarise, write_report
from dq_toolkit.runner import run_suite


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dq_toolkit", description="Run a YAML data quality suite.")
    parser.add_argument("--config", type=Path, required=True, help="path to the YAML suite")
    parser.add_argument("--output", type=Path, default=Path("reports/dq_report.html"), help="HTML report path")
    parser.add_argument(
        "--fail-on-error",
        action="store_true",
        help="exit with code 1 if any error-severity check fails (use this to gate a pipeline)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    results = run_suite(config)
    for result in results:
        print(f"[{result.status.value.upper():4}] {result.table}.{result.check} ({result.target}): {result.message}")
    summary = summarise(results)
    path = write_report(results, config.name, args.output)
    print(f"\n{summary.passed}/{summary.total} passed, {summary.failed} failed, {summary.warnings} warning(s)")
    print(f"Report written to {path}")
    return 1 if args.fail_on_error and summary.failed else 0


if __name__ == "__main__":
    sys.exit(main())
