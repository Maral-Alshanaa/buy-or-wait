"""Load the CSV files and normalise every event to the user's home currency."""
import bisect
import csv
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from .vision import amount_from_image

D = date.fromisoformat


def rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@dataclass
class Event:
    id: str
    type: str
    desc: str
    category: str
    direction: str
    amount: float
    date: date
    status: str
    linked: str
    flexibility: str
    min_allowed: float
    from_image: bool = False


class Dataset:
    def __init__(self, root: Path):
        self.root = root
        self.profiles = {r["user_id"]: r for r in rows(root / "financial_profiles.csv")}
        self.rates = defaultdict(list)
        for r in rows(root / "exchange_rates.csv"):
            self.rates[r["from_currency"], r["to_currency"]].append((D(r["rate_date"]), float(r["rate"])))
        for v in self.rates.values():
            v.sort()
        self.options = defaultdict(list)
        for r in rows(root / "request_payment_options.csv"):
            self.options[r["request_id"]].append(r)
        self.messages = defaultdict(list)
        for r in rows(root / "messages.csv"):
            self.messages[r["user_id"]].append(r)
        images = {r["related_event_id"]: r["image_id"] for r in rows(root / "images.csv")}
        self.events = defaultdict(list)
        for r in rows(root / "financial_events.csv"):
            when = D(r["settlement_date"] or r["event_date"])
            from_image = not r["amount"]
            if r["direction"] == "non_cash":
                continue
            if from_image:
                if r["event_id"] not in images:
                    raise ValueError(f"{r['event_id']}: blank amount and no image")
                path = root / "media" / "images" / f"{images[r['event_id']]}.png"
                amount = amount_from_image(path, r["description"], str(when))
            else:
                amount = float(r["amount"])
            home = self.profiles[r["user_id"]]["home_currency"]
            amount = self.convert(amount, r["currency"], home, when)
            floor = r["minimum_allowed_amount"]
            self.events[r["user_id"]].append(Event(
                r["event_id"], r["event_type"], r["description"], r["category"], r["direction"],
                amount, when, r["status"], r["linked_event_id"], r["flexibility"],
                self.convert(float(floor), r["currency"], home, when) if floor else 0.0, from_image))

    def convert(self, amount, src, dst, when):
        """Rate of the latest date on or before `when` (the first rate if none)."""
        if src == dst:
            return amount
        table = self.rates[src, dst]
        i = bisect.bisect_right([d for d, _ in table], when) - 1
        return round(amount * table[max(i, 0)][1], 2)
