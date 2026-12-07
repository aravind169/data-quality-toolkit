# Data Quality Toolkit

[![tests](https://github.com/aravind169/data-quality-toolkit/actions/workflows/tests.yml/badge.svg)](https://github.com/aravind169/data-quality-toolkit/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.13-blue)
![DuckDB](https://img.shields.io/badge/DuckDB-2.0-yellow)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

A small, reusable Python package for **data quality checks defined in YAML and executed as SQL**. Point it at your tables, list the rules each one must meet, and it produces an **HTML report**. The report shows pass, fail or warning for every check, the metric behind it, and the exact SQL it ran, so any failure can be reproduced in seconds.

It covers the checks I find myself writing again and again in BI work: null rates, duplicates, referential integrity, accepted values, freshness, and **row-count and sum reconciliation between a source and a target table**.

![Sample HTML report](docs/report_screenshot.png)

*The report produced by the demo suite against deliberately "dirty" synthetic data. The raw HTML is in [docs/sample_report.html](docs/sample_report.html).*

---

## Architecture

```mermaid
flowchart LR
    Y[dq_config.yml<br/>sources + checks] --> C[config.py<br/>parse and validate]
    CSV[(CSV sources)] --> L[runner.py<br/>load into DuckDB]
    C --> R[runner.py<br/>run each check]
    L --> R
    R --> K[checks.py<br/>one SQL query per check]
    K --> RES[CheckResult<br/>status, metric, threshold,<br/>message, SQL]
    RES --> H[report.py + Jinja2<br/>HTML report]
    RES --> CLI[CLI output +<br/>exit code for CI gating]
```

### Design decisions

| Decision | Why |
| --- | --- |
| **Every check is one SQL query** | SQL is the common language of BI teams. The generated SQL is shown in the report and can be pasted straight into a query window to investigate. |
| **Checks are plain functions with keyword-only parameters** | YAML parameters map one-to-one to function arguments. Adding a new check means writing one function and adding it to the `CHECKS` registry. |
| **Config is validated before anything runs** | Unknown checks, misspelt parameters, missing parameters and bad severities fail early with a message that says exactly what to fix. |
| **`severity: warn`** | Not every rule should stop a load. A warning shows in the report but doesn't fail the run. |
| **`--fail-on-error` exit code** | The same suite can gate a pipeline step in Azure DevOps, GitHub Actions or an orchestrator. |
| **DuckDB engine** | It runs anywhere with no server. The SQL is standard, so the checks port easily to SQL Server or Fabric. |
| **Fixed `as_of` option** | Freshness checks are reproducible in tests and demos instead of depending on the wall clock. |

---

## Available checks

| Check | Parameters | Fails when |
| --- | --- | --- |
| `null_rate` | `column`, `max_null_rate` (0-1, default 0) | Share of null values exceeds the threshold |
| `duplicates` | `columns` (list), `max_duplicates` (default 0) | More than N extra rows share the same key |
| `referential_integrity` | `column`, `to_table`, `to_column` | Any non-null value has no matching parent row |
| `accepted_values` | `column`, `values` (list) | Any non-null value is outside the list (the report shows examples) |
| `freshness` | `column`, `max_age_hours` | The newest timestamp is older than allowed at `as_of` |
| `row_count_match` | `compare_to`, `tolerance_pct` (default 0) | Row counts of the two tables differ by more than the tolerance |
| `sum_match` | `column`, `compare_to`, `compare_column`, `tolerance` (default 0.01) | Column totals differ by more than an absolute tolerance |
| `custom_sql` | `name`, `sql`, `max_failing_rows` (default 0) | Your query returns more failing rows than allowed |

Any check also accepts `severity: warn`.

### Example config

```yaml
name: Synthetic sales feed (demo)
as_of: "2026-01-01T09:00:00"

sources:
  customers: data/customers.csv
  orders: data/orders.csv
  fact_orders: data/fact_orders.csv

checks:
  customers:
    - null_rate: {column: email, max_null_rate: 0.02, severity: warn}
    - duplicates: {columns: [customer_id]}
    - accepted_values: {column: state, values: [NSW, VIC, QLD, WA, SA, TAS, ACT, NT]}
  orders:
    - referential_integrity: {column: customer_id, to_table: customers, to_column: customer_id}
    - freshness: {column: loaded_at, max_age_hours: 24}
    - custom_sql:
        name: order_total must not be negative
        sql: SELECT COUNT(*) FROM orders WHERE order_total < 0
  fact_orders:
    - row_count_match: {compare_to: orders, tolerance_pct: 0}
    - sum_match: {column: net_amount, compare_to: orders, compare_column: order_total, tolerance: 0.01}
```

The full demo suite is in [demo/dq_config.yml](demo/dq_config.yml).

---

## Tech stack

- **Python 3.13**: package, CLI
- **DuckDB**: SQL execution engine
- **PyYAML**: check configuration
- **Jinja2**: self-contained HTML report (autoescaped)
- **Faker + numpy + pandas**: seeded dirty demo data
- **pytest + GitHub Actions**: tests on every push, with the demo report uploaded as a build artifact

---

## How to run

Requires Python 3.11+.

```bash
git clone https://github.com/aravind169/data-quality-toolkit.git
cd data-quality-toolkit
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python demo/generate_dirty_data.py                         # seeded dirty data -> demo/data/
python -m dq_toolkit --config demo/dq_config.yml           # -> reports/dq_report.html
python -m pytest                                           # 32 tests
```

Add `--fail-on-error` to return exit code 1 when any error-severity check fails, which is useful as a pipeline gate.

### Use it from Python

```python
from pathlib import Path
from dq_toolkit import load_config, run_suite, write_report

results = run_suite(load_config(Path("my_suite.yml")))
write_report(results, "Nightly load", Path("reports/nightly.html"))
failed = [r for r in results if r.status.value == "fail"]
```

---

## The dirty demo data

[`demo/generate_dirty_data.py`](demo/generate_dirty_data.py) creates a seeded synthetic sales feed: customers, source orders and a "warehouse" copy of those orders. It injects a known number of each defect:

| Injected defect | Count | Caught by |
| --- | --- | --- |
| Customer emails set to null | 45 | `null_rate` (warning: 4.45% vs 2% allowed) |
| Customer records re-sent with the same ID | 12 | `duplicates` |
| Invalid state codes (`Vic`, `N.S.W`, `XX`) | 9 | `accepted_values` |
| Orders for customers that don't exist | 40 | `referential_integrity` |
| Invalid order statuses (`COMPLETED`, `shipped`, `unknown`) | 25 | `accepted_values` |
| Negative order totals | 6 | `custom_sql` |
| Last load 75 hours before the run | n/a | `freshness` |
| Rows lost between source and warehouse | 15 | `row_count_match` |
| Totals altered in the warehouse (plus the lost rows) | 4 | `sum_match` |

```
$ python -m dq_toolkit --config demo/dq_config.yml
[PASS] customers.null_rate (customer_id): 0 of 1,012 rows are null (0.00%)
[WARN] customers.null_rate (email): 45 of 1,012 rows are null (4.45%)
[FAIL] customers.duplicates (customer_id): 12 key values appear more than once (12 extra rows)
[FAIL] customers.accepted_values (state): 9 rows have unexpected values: 'Vic', 'XX', 'N.S.W'
[PASS] customers.accepted_values (segment): 0 rows have unexpected values
[PASS] orders.duplicates (order_id): 0 key values appear more than once (0 extra rows)
[PASS] orders.null_rate (customer_id): 0 of 5,000 rows are null (0.00%)
[FAIL] orders.referential_integrity (customer_id -> customers.customer_id): 40 rows reference a missing customers.customer_id
[FAIL] orders.accepted_values (status): 25 rows have unexpected values: 'shipped', 'unknown', 'COMPLETED'
[FAIL] orders.freshness (loaded_at): latest loaded_at is 2025-12-29 06:00, 75.0 hours before 2026-01-01 09:00
[FAIL] orders.custom_sql (order_total must not be negative): 6 rows break the rule 'order_total must not be negative'
[PASS] fact_orders.duplicates (order_id): 0 key values appear more than once (0 extra rows)
[FAIL] fact_orders.row_count_match (vs orders): fact_orders: 4,985 rows, orders: 5,000 rows (-15)
[FAIL] fact_orders.sum_match (net_amount vs orders.order_total): fact_orders: 613,088.50, orders: 615,043.64 (difference -1,955.14)

5/14 passed, 8 failed, 1 warning(s)
```

---

## What the tests check

32 tests in three files:

- **`tests/test_checks.py`** (19 unit tests): every check runs against small in-memory tables, with at least one passing and one failing case. They confirm the metric is exact (e.g. a 25% null rate, 1 orphan, a signed +5.00 sum difference), that nulls are excluded from orphan counts, that composite keys work, that apostrophes in accepted values are escaped, and that the SQL stored on each result is runnable.
- **`tests/test_config_and_report.py`** (9 tests): a valid config parses, and each kind of invalid config (unknown check, missing or unknown parameter, bad severity, undeclared table) raises a clear `ConfigError`. It also covers warn-versus-fail status logic, summary counts, and that the HTML report escapes values. That last test caught a real autoescaping bug during development.
- **`tests/test_demo.py`** (4 end-to-end tests): the demo suite runs on freshly generated dirty data and must report **exactly** the number of defects injected. The CLI must write the report and return exit code 1 with `--fail-on-error`.

---

## What I'd do next

- **Run checks against live databases.** Add connectors for SQL Server, Azure SQL and Fabric Lakehouse SQL endpoints, so checks run where the data lives instead of on CSV extracts.
- **History and trends.** Persist results to a table so a Power BI page can show data quality over time and alert when a metric drifts.
- **Statistical checks.** Add volume anomaly detection (row count outside N standard deviations of the last 30 loads) and distribution drift.
- **Row-level failure samples.** Store a sample of failing rows with each result for faster triage.
- **Package it.** Add a `pyproject.toml` and publish it so pipelines can `pip install` it.

---

## Author

**Aravind Sanjeevi**, Business Intelligence Developer, Adelaide · [LinkedIn](https://www.linkedin.com/in/aravind-sanjeevi)

Licensed under the [MIT Licence](LICENSE).
