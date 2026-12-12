#!/usr/bin/env python3
"""Check output.csv against the rules of the problem statement.

Reads the raw CSV files directly and does not reuse the planner, so a planner
bug cannot hide itself. It checks structure and rules, not forecast accuracy.
"""
import csv
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUS = {"affordable_now", "affordable_with_plan", "affordable_later", "not_affordable"}
METHODS = {"full_payment", "partial_payment", "installments", "wait", "not_recommended"}


def read(name):
    with open(ROOT / "dataset" / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def check(path):
    requests = {r["request_id"]: r for r in read("requests.csv")}
    profiles = {r["user_id"]: r for r in read("financial_profiles.csv")}
    events = {r["event_id"]: r for r in read("financial_events.csv")}
    options = read("request_payment_options.csv")
    with open(path, newline="", encoding="utf-8") as f:
        out = list(csv.DictReader(f))
    errors = []
    if [r["request_id"] for r in out] != list(requests):
        errors.append("request ids or order differ from requests.csv")
    for r in out:
        q = requests.get(r["request_id"])
        if not q:
            continue
        p = profiles[q["user_id"]]
        bad = lambda msg: errors.append(f"{r['request_id']}: {msg}")
        total, safe = float(q["requested_amount"]), float(r["amount_safe_to_pay"])
        method, status = r["recommended_payment_method"], r["affordability_status"]
        start = date.fromisoformat(q["request_date"])
        if not 0 <= safe <= total:
            bad("amount_safe_to_pay out of bounds")
        if status not in STATUS or method not in METHODS:
            bad("unknown status or method")
        plan = [] if r["payment_plan"] == "none" else [
            (date.fromisoformat(d), float(a)) for d, a in
            (x.split(":") for x in r["payment_plan"].split("|"))]
        if plan != sorted(plan):
            bad("plan not chronological")
        if plan and plan[-1][0] > date.fromisoformat(q["desired_completion_date"]):
            bad("plan finishes after the deadline")
        accepts = p["payment_methods_user_will_consider"].split("|")
        needed = "full_payment" if method == "wait" else method
        if method != "not_recommended" and needed not in accepts:
            bad("user does not accept this method")
        if (method == "not_recommended") != (status == "not_affordable"):
            bad("status and method disagree")
        if status == "affordable_now" and r["earliest_date_for_full_payment"] != str(start):
            bad("affordable_now needs earliest = request_date")
        if method in ("full_payment", "wait") and (len(plan) != 1 or abs(plan[0][1] - total) > .01):
            bad("full/wait plan must be one full payment")
        if method == "partial_payment":
            if (status != "affordable_with_plan" or q["allows_partial_payment"].lower() != "true"
                    or len(plan) != 2 or plan[0] != (start, safe)
                    or abs(sum(a for _, a in plan) - total) > .01
                    or str(plan[1][0]) != r["earliest_date_for_full_payment"]):
                bad("invalid partial payment")
        if method == "installments":
            def matches(o):
                n = int(o["number_of_payments"])
                if (o["request_id"] != r["request_id"] or o["payment_method"] != "installments"
                        or n > int(float(p["max_installment_months"] or 0))):
                    return False
                first = date.fromisoformat(o["first_payment_date"])
                step = timedelta(days=int(float(o["payment_frequency_days"])))
                return plan == [(first + step * i, float(o["payment_amount"])) for i in range(n)]
            if not any(map(matches, options)):
                bad("installments do not match any offered option")
        changes = [] if r["spending_changes_needed"] == "none" else r["spending_changes_needed"].split("|")
        if len(changes) > 3 or len({c.split(":")[1] for c in changes}) != len(changes):
            bad("too many or overlapping spending changes")
        for change in changes:
            kind, eid, *value = change.split(":")
            e = events[eid]
            allowed = p["expense_categories_user_is_willing_to_" + ("stop" if kind == "stop" else "reduce")]
            word = "stoppable" if kind == "stop" else "reducible"
            if (e["user_id"] != q["user_id"] or word not in e["flexibility"]
                    or e["category"] not in allowed.split("|")
                    or e["category"] in p["expense_categories_to_protect"].split("|")):
                bad(f"change not permitted: {change}")
    return errors, len(out)


if __name__ == "__main__":
    errors, n = check(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "output.csv")
    print(f"Checked {n} rows: {len(errors)} violations")
    print(*errors[:30], sep="\n")
    sys.exit(bool(errors))
