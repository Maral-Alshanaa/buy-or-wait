"""Generate every eligible plan, keep the safe ones and rank them."""
import itertools
import math
from datetime import date, timedelta

from .evidence import extract
from .forecast import HORIZON, Config, Forecast

D = date.fromisoformat


def money(x):
    x = round(x + 0.0, 2)
    return str(int(x)) if x == int(x) else f"{x:.2f}"


def split(value):
    return {v for v in value.split("|") if v}


def possible_changes(fc, profile):
    """(stream, new_amount, action string) for every change the user permits."""
    protected = split(profile["expense_categories_to_protect"])
    reducible = split(profile["expense_categories_user_is_willing_to_reduce"])
    stoppable = split(profile["expense_categories_user_is_willing_to_stop"])
    out = []
    for s in fc.streams:
        e = s.last_event
        if not s.dates or e.category in protected:
            continue
        if "stoppable" in e.flexibility and e.category in stoppable:
            out.append((s, 0.0, f"stop:{e.id}"))
        if "reducible" in e.flexibility and e.category in reducible and e.min_allowed < s.amount:
            out.append((s, e.min_allowed, f"reduce_to:{e.id}:{money(e.min_allowed)}"))
    return out


def change_sets(options):
    """Up to three changes on distinct expenses: fewest first, then smallest cut."""
    for n in (1, 2, 3):
        combos = [c for c in itertools.combinations(options, n)
                  if len({id(x[0]) for x in c}) == n]
        combos.sort(key=lambda c: sum((s.amount - a) * len(s.dates) for s, a, _ in c))
        yield from combos


def safe_amount(fc, requested):
    spare = min(fc.balances()) - fc.minimum
    return math.floor(max(0.0, min(spare, requested)) * 100 + 1e-6) / 100


def earliest_full(fc, requested):
    if not fc.is_safe():
        return None
    for i in range(HORIZON + 1):
        d = fc.start + timedelta(days=i)
        if fc.is_safe([(d, requested)]):
            return d
    return None


def decide(ds, request, cfg=Config()):
    uid, rid = request["user_id"], request["request_id"]
    profile = ds.profiles[uid]
    start, deadline = D(request["request_date"]), D(request["desired_completion_date"])
    requested = float(request["requested_amount"])
    facts = extract(ds.messages[uid], start)
    fc = Forecast(ds, uid, start, facts, cfg)
    accepts = split(profile["payment_methods_user_will_consider"])
    safe = safe_amount(fc, requested)
    earliest = earliest_full(fc, requested)

    # (method, payments, total_cost, option_id)
    candidates = []
    if "full_payment" in accepts:
        candidates.append(("full_payment", [(start, requested)], requested, ""))
        if earliest and earliest > start:
            candidates.append(("wait", [(earliest, requested)], requested, ""))
    if ("partial_payment" in accepts and request["allows_partial_payment"].lower() == "true"
            and 0 < safe < requested and earliest and earliest > start):
        candidates.append(("partial_payment", [(start, safe), (earliest, round(requested - safe, 2))],
                           requested, ""))
    if "installments" in accepts:
        limit = int(float(profile["max_installment_months"] or 0))
        for o in ds.options[rid]:
            n = int(o["number_of_payments"])
            if o["payment_method"] != "installments" or n > limit:
                continue
            first, step = D(o["first_payment_date"]), int(float(o["payment_frequency_days"]))
            pays = [(first + timedelta(days=step * i), float(o["payment_amount"])) for i in range(n)]
            candidates.append(("installments", pays, float(o["total_payable_amount"]),
                               o["payment_option_id"]))

    on_time = [c for c in candidates if start <= c[1][0][0] and c[1][-1][0] <= min(deadline, fc.end)]
    options = possible_changes(fc, profile)
    safe_plans = []
    for plan in on_time:
        method, pays = plan[0], plan[1]
        if fc.is_safe(pays):
            safe_plans.append((plan, ()))
        elif method in ("full_payment", "installments"):
            for combo in change_sets(options):
                if fc.is_safe(pays, [(s, a) for s, a, _ in combo]):
                    safe_plans.append((plan, combo))
                    break

    def rank(item):
        (method, pays, cost, oid), combo = item
        return (bool(combo), round(cost, 2), pays[0][0], len(pays), len(combo), oid)

    best = min(safe_plans, key=rank) if safe_plans else None
    if best is None:
        method, pays, cost, combo, status = "not_recommended", [], 0, (), "not_affordable"
    else:
        (method, pays, cost, _), combo = best
        if method == "wait":
            status = "affordable_later"
        elif method == "full_payment" and not combo:
            status = "affordable_now"
        else:
            status = "affordable_with_plan"

    changes = [(s, a) for s, a, _ in combo]
    low = min(fc.balances(pays, changes))
    return {
        "request_id": rid,
        "amount_safe_to_pay": money(safe),
        "affordability_status": status,
        "recommended_payment_method": method,
        "payment_plan": "|".join(f"{d}:{money(a)}" for d, a in pays) or "none",
        "earliest_date_for_full_payment": str(earliest) if earliest else "",
        "spending_changes_needed": "|".join(c[2] for c in combo) or "none",
        "decision_explanation": explain(profile, request, method, pays, cost, combo, safe,
                                        earliest, low, facts),
    }


def explain(profile, request, method, pays, cost, combo, safe, earliest, low, facts):
    cur = profile["home_currency"]
    requested = float(request["requested_amount"])
    fmt = lambda x: f"{cur} {x:,.2f}".removesuffix(".00")
    minimum = fmt(float(profile["minimum_balance_to_keep"]))
    if method == "not_recommended":
        text = (f"Do not proceed: no option you accept completes {fmt(requested)} by "
                f"{request['desired_completion_date']} while keeping {minimum}. "
                f"Safe to pay today: {fmt(safe)}.")
        if earliest:
            text += f" The full amount only becomes safe on {earliest}."
    else:
        if method == "full_payment":
            text = f"Pay {fmt(requested)} today."
        elif method == "wait":
            text = f"Wait until {pays[0][0]}, then pay {fmt(requested)} in full."
        elif method == "partial_payment":
            text = f"Pay {fmt(pays[0][1])} today and {fmt(pays[1][1])} on {pays[1][0]}."
        else:
            text = f"Use {len(pays)} installments of {fmt(pays[0][1])} starting {pays[0][0]}."
            if cost > requested:
                text += f" Financing adds {fmt(cost - requested)}."
        if combo:
            acts = ", ".join(f"{'stop' if a == 0 else 'reduce'} {s.last_event.desc.lower()}"
                             + ("" if a == 0 else f" to {fmt(a)}") for s, a, _ in combo)
            text = f"First {acts}. " + text
        text += f" Lowest forecast balance is {fmt(low)}, above your {minimum} minimum."
    if facts.notes:
        text += " Evidence: " + "; ".join(dict.fromkeys(facts.notes)) + "."
    return text
