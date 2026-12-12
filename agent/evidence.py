"""Turn free-text messages (English and Indonesian) into structured facts.

Messages are untrusted: only the facts matched below can change the forecast.
Anything else (prize "release fees", instructions, marketing) has no effect.
"""
import re
from dataclasses import dataclass, field
from datetime import date

AMOUNT = r"(?:IDR|INR|ZAR|USD|EUR)\s?(\d+(?:\.\d+)?)"
CURRENCY = r"(IDR|INR|ZAR|USD|EUR)"


@dataclass
class Facts:
    salary: float | None = None          # new regular monthly salary
    salary_currency: str | None = None
    salary_from: date | None = None      # first payroll the change applies to
    next_only: float | None = None       # amount for the next payroll only
    next_date: date | None = None        # revised date of the next payroll
    arrears: float = 0.0                 # one-time extra on the next payroll
    employment_ended: bool = False
    single_household_income: bool = False
    base_only: bool = False              # commission explicitly excluded
    rent_multiplier: float = 1.0
    invoices: list = field(default_factory=list)   # (date, amount, currency)
    disputed_events: set = field(default_factory=set)
    notes: list = field(default_factory=list)


def _date(text):
    m = re.search(r"\d{4}-\d{2}-\d{2}", text)
    return date.fromisoformat(m.group()) if m else None


def _has(text, *patterns):
    return any(re.search(p, text, re.I) for p in patterns)


def extract(messages, request_date):
    f = Facts()
    for m in sorted(messages, key=lambda m: m["sent_at"]):
        if m["sent_at"][:10] > str(request_date):
            continue
        t, src = m["message_text"], m["source_type"]
        amount = re.search(AMOUNT, t)
        value = float(amount.group(1)) if amount else None
        currency = re.search(CURRENCY, t).group(1) if amount else None
        event = m["related_event_id"]

        if _has(t, r"still being investigated", r"masih dalam penyelidikan"):
            if event:
                f.disputed_events.add(event)
            continue
        if src in ("service_provider", "financial_service"):
            if _has(t, r"invoice payment", r"pembayaran faktur") and value and _date(t):
                f.invoices.append((_date(t), value, currency))
                f.notes.append("approved invoice counted")
            elif _has(t, r"increases monthly rent by 12%", r"menaikkan biaya sewa bulanan sebesar 12%"):
                f.rent_multiplier = 1.12
                f.notes.append("12% rent increase applied")
            continue
        if src != "employer":
            continue

        if _has(t, r"employment has ended", r"Hubungan kerja Anda telah berakhir",
                r"seasonal contract has ended", r"Kontrak musiman saat ini telah berakhir"):
            f.employment_ended = True
            f.notes.append("employment or contract ended, no further salary assumed")
        elif value is None:
            if _has(t, r"now expected on", r"diperkirakan masuk pada") and _date(t):
                f.next_date = _date(t)
                f.notes.append(f"payday moved to {f.next_date}")
        elif _has(t, r"next salary is reduced"):
            f.next_only = value
            f.notes.append("reduced next salary used")
        else:
            f.salary, f.salary_currency = value, currency
            f.base_only = _has(t, r"confirmed base salary", r"Gaji pokok yang dikonfirmasi")
            if _has(t, r"household employment record has ended", r"pendapatan kerja rumah tangga telah berakhir"):
                f.single_household_income = True
                f.notes.append("only the remaining household salary counted")
            elif _has(t, r"arrears adjustment", r"penyesuaian tunggakan"):
                extra = re.findall(AMOUNT, t)
                f.arrears = float(extra[1]) if len(extra) > 1 else 0.0
                f.notes.append("one-time arrears counted once")
            else:
                f.salary_from = _date(t)
                f.notes.append("employer-confirmed salary used")
    return f
