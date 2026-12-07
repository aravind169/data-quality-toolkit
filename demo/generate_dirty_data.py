"""Generate a seeded synthetic dataset with deliberately injected data quality issues.

Three tables simulate a small sales feed:

* ``customers``: customer master data
* ``orders``: the source system extract
* ``fact_orders``: the same orders after loading into a "warehouse"

The issues injected are listed in ``INJECTED`` so the demo (and the tests) know
exactly what the checks should find.

Run: ``python demo/generate_dirty_data.py``
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

SEED = 2024
N_CUSTOMERS = 1_000
N_ORDERS = 5_000
LAST_LOAD = datetime(2025, 12, 29, 6, 0)  # three days before the suite's as_of: stale on purpose
OUTPUT_DIR = Path(__file__).parent / "data"

STATES = ["NSW", "VIC", "QLD", "WA", "SA", "TAS", "ACT", "NT"]
SEGMENTS = ["Consumer", "Premium", "Business"]
STATUSES = ["completed", "cancelled", "refunded"]

# Exact counts of each defect, so expected check results are known in advance.
INJECTED: dict[str, int] = {
    "customer_null_emails": 45,
    "customer_duplicate_ids": 12,
    "customer_invalid_states": 9,
    "order_orphan_customers": 40,
    "order_invalid_statuses": 25,
    "order_negative_totals": 6,
    "fact_missing_rows": 15,
    "fact_altered_totals": 4,
}


def make_customers(rng: np.random.Generator, fake: Faker) -> pd.DataFrame:
    """Clean customer master, then inject nulls, duplicate IDs and bad state codes."""
    customers = pd.DataFrame(
        {
            "customer_id": [f"C{n:05d}" for n in range(1, N_CUSTOMERS + 1)],
            "full_name": [fake.name() for _ in range(N_CUSTOMERS)],
            "email": [f"customer{n}@example.com" for n in range(1, N_CUSTOMERS + 1)],
            "state": rng.choice(STATES, size=N_CUSTOMERS),
            "segment": rng.choice(SEGMENTS, size=N_CUSTOMERS, p=[0.7, 0.2, 0.1]),
        }
    )
    null_rows = rng.choice(N_CUSTOMERS, INJECTED["customer_null_emails"], replace=False)
    customers.loc[null_rows, "email"] = None

    bad_state_rows = rng.choice(N_CUSTOMERS, INJECTED["customer_invalid_states"], replace=False)
    customers.loc[bad_state_rows, "state"] = rng.choice(["N.S.W", "Vic", "XX"], size=len(bad_state_rows))

    # Re-sent records with the same ID (a classic double-load from a source system).
    duplicates = customers.sample(INJECTED["customer_duplicate_ids"], random_state=SEED)
    return pd.concat([customers, duplicates], ignore_index=True)


def make_orders(rng: np.random.Generator) -> pd.DataFrame:
    """Clean orders, then inject orphan customers, invalid statuses and negative totals."""
    order_dates = pd.Timestamp("2025-01-01") + pd.to_timedelta(rng.integers(0, 362, N_ORDERS), unit="D")
    orders = pd.DataFrame(
        {
            "order_id": [f"O{n:06d}" for n in range(1, N_ORDERS + 1)],
            "customer_id": [f"C{n:05d}" for n in rng.integers(1, N_CUSTOMERS + 1, N_ORDERS)],
            "order_date": order_dates.date,
            "status": rng.choice(STATUSES, size=N_ORDERS, p=[0.9, 0.07, 0.03]),
            "order_total": np.round(rng.gamma(2.0, 60.0, N_ORDERS) + 5, 2),
        }
    )
    # Nightly loads; the most recent one is LAST_LOAD.
    days_before_last = (order_dates.max() - order_dates).days
    orders["loaded_at"] = [LAST_LOAD - timedelta(days=int(d)) for d in days_before_last]

    orphan_rows = rng.choice(N_ORDERS, INJECTED["order_orphan_customers"], replace=False)
    orders.loc[orphan_rows, "customer_id"] = [f"C9{n:04d}" for n in range(len(orphan_rows))]

    status_rows = rng.choice(N_ORDERS, INJECTED["order_invalid_statuses"], replace=False)
    orders.loc[status_rows, "status"] = rng.choice(["COMPLETED", "shipped", "unknown"], size=len(status_rows))

    negative_rows = rng.choice(N_ORDERS, INJECTED["order_negative_totals"], replace=False)
    orders.loc[negative_rows, "order_total"] = -orders.loc[negative_rows, "order_total"]
    return orders


def make_fact_orders(rng: np.random.Generator, orders: pd.DataFrame) -> pd.DataFrame:
    """The warehouse copy of orders: a few rows lost in the load and a few totals changed."""
    fact = orders[["order_id", "customer_id", "order_date", "order_total"]].rename(
        columns={"order_total": "net_amount"}
    )
    dropped = rng.choice(len(fact), INJECTED["fact_missing_rows"], replace=False)
    fact = fact.drop(index=dropped).reset_index(drop=True)
    altered = rng.choice(len(fact), INJECTED["fact_altered_totals"], replace=False)
    fact.loc[altered, "net_amount"] = np.round(fact.loc[altered, "net_amount"] * 1.1, 2)
    return fact


def generate(output_dir: Path = OUTPUT_DIR) -> dict[str, int]:
    """Write all three CSVs to ``output_dir`` and return their row counts."""
    rng = np.random.default_rng(SEED)
    fake = Faker("en_AU")
    fake.seed_instance(SEED)
    orders = make_orders(rng)
    tables = {
        "customers": make_customers(rng, fake),
        "orders": orders,
        "fact_orders": make_fact_orders(rng, orders),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        frame.to_csv(output_dir / f"{name}.csv", index=False)
    return {name: len(frame) for name, frame in tables.items()}


if __name__ == "__main__":
    for table, rows in generate().items():
        print(f"demo/data/{table}.csv: {rows:,} rows")
