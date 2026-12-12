#!/usr/bin/env python3
"""Predict every row of dataset/requests.csv and write output.csv."""
import argparse
import csv
from pathlib import Path

from agent.data import Dataset, rows
from agent.planner import decide

ROOT = Path(__file__).resolve().parent
COLUMNS = ["request_id", "amount_safe_to_pay", "affordability_status", "recommended_payment_method",
           "payment_plan", "earliest_date_for_full_payment", "spending_changes_needed",
           "decision_explanation"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset", type=Path, default=ROOT / "dataset")
    p.add_argument("--out", type=Path, default=ROOT / "output.csv")
    p.add_argument("--request", help="explain a single request_id (also works on samples)")
    a = p.parse_args()
    ds = Dataset(a.dataset)
    requests = rows(a.dataset / "requests.csv")
    if a.request:
        every = requests + rows(a.dataset / "sample_requests.csv")
        match = next((r for r in every if r["request_id"] == a.request), None)
        if not match:
            raise SystemExit(f"Unknown request_id: {a.request}")
        for k, v in decide(ds, match).items():
            print(f"{k:32} {v}")
        return
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(decide(ds, r) for r in requests)
    print(f"Wrote {len(requests)} predictions to {a.out}")


if __name__ == "__main__":
    main()
