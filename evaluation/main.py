#!/usr/bin/env python3
"""Score the agent on the 25 solved samples and compare modelling choices."""
import itertools
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.data import Dataset, rows          # noqa: E402
from agent.forecast import Config             # noqa: E402
from agent.planner import decide              # noqa: E402

EXACT = ["affordability_status", "recommended_payment_method", "payment_plan",
         "earliest_date_for_full_payment", "spending_changes_needed"]


def score(ds, samples, cfg):
    hits = dict.fromkeys(EXACT, 0)
    errors, misses = [], []
    for s in samples:
        got = decide(ds, s, cfg)
        for k in EXACT:
            same = got[k] == s[k]
            if k == "payment_plan" and s[k] != "none" and got[k] != "none":
                parse = lambda v: [(p.split(":")[0], round(float(p.split(":")[1]), 2)) for p in v.split("|")]
                same = parse(got[k]) == parse(s[k])
            hits[k] += same
        # error relative to the requested amount, so currencies are comparable
        errors.append(abs(float(got["amount_safe_to_pay"]) - float(s["amount_safe_to_pay"]))
                      / float(s["requested_amount"]))
        if got["recommended_payment_method"] != s["recommended_payment_method"]:
            misses.append((s["request_id"], s["recommended_payment_method"], got["recommended_payment_method"]))
    return hits, statistics.fmean(errors), statistics.median(errors), misses


def naive_accuracy(ds, samples):
    """Baseline: "affordable now" whenever balance - minimum covers the request."""
    hit = 0
    for s in samples:
        p = ds.profiles[s["user_id"]]
        spare = float(p["current_available_balance"]) - float(p["minimum_balance_to_keep"])
        guess = "affordable_now" if spare >= float(s["requested_amount"]) else "not_affordable"
        hit += guess == s["affordability_status"]
    return hit


def main():
    ds = Dataset(ROOT / "dataset")
    samples = rows(ROOT / "dataset" / "sample_requests.csv")
    n = len(samples)
    print("Modelling choices (variable spend x monthly bills):")
    for v, m in itertools.product(["mean", "median", "max", "last"], ["mean3", "mean", "last", "max"]):
        hits, mean, med, _ = score(ds, samples, Config(v, m))
        print(f"  {v:7}{m:7} fields={sum(hits.values()):3}/{5 * n}  safe_err mean={mean:.3f} median={med:.3f}")
    print("\nIncome assumptions (irregular income share x base-salary conflict rule):")
    for g, b in itertools.product([0.0, 0.5, 0.8], ["message", "lower"]):
        hits, mean, _, _ = score(ds, samples, Config(irregular_income=g, base_salary_rule=b))
        print(f"  {g:<4}{b:8} fields={sum(hits.values()):3}/{5 * n}  safe_err mean={mean:.3f}")
    hits, mean, med, misses = score(ds, samples, Config())
    print(f"\nNaive balance-only baseline, status accuracy: {naive_accuracy(ds, samples)}/{n}")
    print("\nDefault configuration:")
    for k, h in hits.items():
        print(f"  {k:32}{h}/{n}")
    print(f"  amount_safe_to_pay error / requested: mean {mean:.3f}, median {med:.3f}")
    print("  method mismatches (id, expected, got):", *misses, sep="\n    ")


if __name__ == "__main__":
    main()
