"""Build the 90-day daily cash-flow forecast."""
import calendar
import statistics
from dataclasses import dataclass
from datetime import date, timedelta

HORIZON = 90

# Salary-type history that repeats monthly. Gig payouts, commissions, bonuses,
# arrears, prorated and final payrolls are not treated as future income.
REGULAR_PAY = {
    "Payroll credit", "Base salary", "Primary household salary", "Second household income",
    "International employer payroll", "New employer payroll", "First-job payroll",
    "Payroll after returning from leave", "Next confirmed salary",
}
ONE_OFF = {"work_expense", "windfall", "investment", "salary"}


@dataclass
class Config:
    """Modelling choices, selected on sample_requests.csv (see evaluation/)."""
    variable_estimator: str = "mean"    # groceries, transport, dining
    monthly_estimator: str = "last"    # utilities and other drifting bills
    irregular_income: float = 0.5       # share of the last 90 days' gig/freelance pay counted
    base_salary_rule: str = "lower"     # "lower" = min(message, settled history)


@dataclass
class Stream:
    """A recurring expense detected from history."""
    last_event: object
    amount: float
    dates: list


def estimate(values, how):
    if how == "mean":
        return statistics.fmean(values)
    if how == "mean3":
        return statistics.fmean(values[-3:])
    if how == "median":
        return statistics.median(values)
    if how == "max":
        return max(values)
    return values[-1]


def add_month(d, k, day=None):
    y, m = divmod(d.year * 12 + d.month - 1 + k, 12)
    return date(y, m + 1, min(day or d.day, calendar.monthrange(y, m + 1)[1]))


def streams(events, start, end, cfg, facts):
    reversed_ids = {e.linked for e in events if e.type == "refund" and e.status == "settled"}
    groups = {}
    for e in events:
        if (e.status == "settled" and e.direction == "debit" and e.date <= start
                and e.category not in ONE_OFF and not e.from_image and e.id not in reversed_ids):
            groups.setdefault(e.category, []).append(e)
    out = []
    for category, hist in groups.items():
        hist.sort(key=lambda e: e.date)
        if len(hist) < 3:
            continue
        gap = statistics.median((b.date - a.date).days for a, b in zip(hist, hist[1:]))
        last = hist[-1]
        if gap <= 0 or (start - last.date).days > gap * 1.6:
            continue                                   # stream has stopped
        monthly = 26 <= gap <= 35
        amounts = [e.amount for e in hist]
        amount = estimate(amounts, cfg.monthly_estimator if monthly else cfg.variable_estimator)
        if category == "rent":
            amount = last.amount * facts.rent_multiplier
        dates, k = [], 1
        while True:
            d = add_month(last.date, k) if monthly else last.date + timedelta(days=round(gap) * k)
            if d > end:
                break
            if d >= start:          # due today but not yet recorded counts too
                dates.append(d)
            k += 1
        out.append(Stream(last, amount, dates))
    return out


def income(events, facts, start, end, convert, cfg):
    """Return [(date, amount)] of expected salary and confirmed invoices."""
    flows = [(d, convert(a, c, d)) for d, a, c in facts.invoices if start < d <= end]
    if facts.employment_ended:
        return flows
    if cfg.irregular_income:
        gig = [e for e in events if e.category == "salary" and e.status == "settled"
               and e.desc not in REGULAR_PAY and 0 <= (start - e.date).days < 90]
        if len(gig) >= 6:
            weekly = sum(e.amount for e in gig) / 90 * 7 * cfg.irregular_income
            flows += [(start + timedelta(days=i), weekly) for i in range(7, HORIZON + 1, 7)]
    pay = [e for e in events if e.category == "salary" and e.desc in REGULAR_PAY]
    scheduled = sorted((e for e in pay if e.status == "scheduled" and e.date >= start), key=lambda e: e.date)
    history = sorted((e for e in pay if e.status == "settled" and e.date <= start), key=lambda e: e.date)

    lines = {}
    for e in history:
        key = e.desc if e.desc == "Second household income" else "main"
        lines.setdefault(key, []).append(e)
    if facts.single_household_income:
        lines.pop("Second household income", None)
    # A salary line with no payment for 45+ days is no longer active.
    lines = {k: v for k, v in lines.items() if (start - v[-1].date).days <= 45}

    if "main" not in lines:
        lines["main"] = []                   # new job: only a confirmation exists
    for key, hist in lines.items():
        main = key == "main"
        first = None
        if main and scheduled:
            first, base = scheduled[0].date, scheduled[0].amount
        elif main and facts.salary_from and facts.salary_from > start:
            first, base = facts.salary_from, hist[-1].amount if hist else None
        elif hist:
            first, base = add_month(hist[-1].date, 1), hist[-1].amount
            if first <= start:
                first = add_month(hist[-1].date, 2)
        elif main and facts.next_date:
            first, base = facts.next_date, None
        if first is None:
            continue
        if main and facts.next_only is not None and hist:
            # A one-off reduction must not be confused with the normal pay level.
            base = regular = statistics.median(e.amount for e in hist[-5:])
        regular = base
        if main and facts.salary is not None:
            regular = convert(facts.salary, facts.salary_currency, first)
            if cfg.base_salary_rule == "lower" and facts.base_only and hist:
                regular = min(regular, hist[-1].amount)
        if regular is None:
            continue
        if main and facts.next_date and facts.next_date > start:
            first = facts.next_date
        k = 0
        while (d := add_month(first, k)) <= end:
            amount = regular
            if main:
                if facts.salary is not None and facts.salary_from and d < facts.salary_from:
                    amount = base
                elif facts.salary is not None and not (cfg.base_salary_rule == "lower" and facts.base_only):
                    amount = convert(facts.salary, facts.salary_currency, d)
                if k == 0:
                    amount = facts.next_only if facts.next_only is not None else amount + facts.arrears
            flows.append((d, amount))
            k += 1
    return flows


def committed(events, facts, start, end):
    """Pending and scheduled debits. Pending credits are never counted."""
    out = []
    for e in events:
        if e.direction != "debit" or e.status not in ("pending", "scheduled"):
            continue
        if "duplicate" in e.desc.lower() and e.id not in facts.disputed_events:
            continue
        d = max(e.date, start)
        if d <= end:
            out.append((d, e))
    return out


class Forecast:
    def __init__(self, ds, user_id, start, facts, cfg):
        events = ds.events[user_id]
        profile = ds.profiles[user_id]
        self.start, self.end = start, start + timedelta(days=HORIZON)
        self.minimum = float(profile["minimum_balance_to_keep"])
        home = profile["home_currency"]
        self.streams = streams(events, start, self.end, cfg, facts)
        due = committed(events, facts, start, self.end)
        # A scheduled bill replaces the projected occurrence of the same category.
        for d, e in due:
            if e.status != "scheduled" or "retry" in e.desc.lower():
                continue
            for s in self.streams:
                if s.last_event.category == e.category:
                    s.dates = [x for x in s.dates if abs((x - d).days) > 10]
        self.base = [0.0] * (HORIZON + 1)
        for d, amount in income(events, facts, start, self.end,
                                lambda a, c, d: ds.convert(a, c, home, d), cfg):
            self.base[(d - start).days] += amount
        for d, e in due:
            self.base[(d - start).days] -= e.amount
        for s in self.streams:
            for d in s.dates:
                self.base[(d - start).days] -= s.amount
        self.opening = float(profile["current_available_balance"])

    def balances(self, payments=(), changes=()):
        """End-of-day balance for each day; `changes` = [(stream, new_amount)]."""
        flow = self.base[:]
        for stream, new_amount in changes:
            for d in stream.dates:
                flow[(d - self.start).days] += stream.amount - new_amount
        for d, amount in payments:
            if d <= self.end:
                flow[(d - self.start).days] -= amount
        out, total = [], self.opening
        for x in flow:
            total += x
            out.append(total)
        return out

    def is_safe(self, payments=(), changes=()):
        return min(self.balances(payments, changes)) >= self.minimum - 0.005
