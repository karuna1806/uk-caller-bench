"""The callers. Every person here is made up, and so is every date of birth and postcode.

Each card has a twin: someone else in the diary who is easy to confuse with the caller. Without
twins a wrong booking could hardly happen, and the test would look easier than real life. There
are four kinds:

- spelling  the names sound the same: Catherine Reid and Katherine Reed
- sound     one sound apart, the kind a phone line blurs: Linda Norris and Linda Morris
- date      the same name with another birthday: David Evans, 13 June and 30 June
- twins     brothers and sisters born on the same day: Mia and Nia Barton
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path

from ..data import ROOT
from ..score import MONTHS, ORDINALS, TENS, UNITS

CARDS = ROOT / "annotations" / "callers.csv"
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class Person:
    first_name: str
    last_name: str
    date_of_birth: date
    postcode: str

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"


@dataclass(frozen=True)
class Card:
    number: int
    kind: str
    person: Person
    twin: Person
    slot: datetime


def load_cards(path: Path = CARDS) -> list[Card]:
    def person(row: dict, prefix: str) -> Person:
        born = date.fromisoformat(row[f"{prefix}date_of_birth"])
        names = (row[f"{prefix}first_name"], row[f"{prefix}last_name"])
        return Person(*names, born, row[f"{prefix}postcode"])

    with path.open(encoding="utf-8", newline="") as f:
        return [
            Card(
                number=int(row["card"]),
                kind=row["kind"],
                person=person(row, ""),
                twin=person(row, "twin_"),
                slot=datetime.strptime(row["slot"], "%Y-%m-%d %H:%M"),
            )
            for row in csv.DictReader(f)
        ]


DETAILS = {
    "name": ("first_name", "last_name"),
    "birthday": ("date_of_birth",),
    "postcode": ("postcode",),
}


def heard_as(card: Card, other: Person, *details: str) -> Card:
    """The same call, with these details written down as somebody else's."""
    theirs = {field: getattr(other, field) for d in details for field in DETAILS[d]}
    return replace(card, person=replace(card.person, **theirs))


def misheard(card: Card) -> Card:
    """One detail is written down as the twin's: the name, or the birthday when they share a name.
    This is the mistake that turns one caller into another."""
    same_name = card.person.name == card.twin.name
    return heard_as(card, card.twin, "birthday" if same_name else "name")


# --- Saying things out loud, the British way --------------------------------------------------


def number_words(n: int) -> str:
    if n < 20:
        return UNITS[n]
    ten = next(w for w, v in TENS.items() if v == n // 10 * 10)
    return ten if n % 10 == 0 else f"{ten} {UNITS[n % 10]}"


def ordinal_words(n: int) -> str:
    if n < 20:
        return ORDINALS[n]
    ten = number_words(n // 10 * 10)
    return f"{ten[:-1]}ieth" if n % 10 == 0 else f"{ten} {ORDINALS[n % 10]}"


def say_year(year: int) -> str:
    if 2000 <= year < 2010:
        return "two thousand" + (f" and {number_words(year % 100)}" if year % 100 else "")
    return f"{number_words(year // 100)} {number_words(year % 100)}"


def say_date(d: date, year: bool = True) -> str:
    day = f"the {ordinal_words(d.day)} of {MONTHS[d.month - 1].title()}"
    return f"{day}, {say_year(d.year)}" if year else day


def say_time(t: datetime) -> str:
    hour = number_words((t.hour - 1) % 12 + 1)
    return {0: f"{hour} o'clock", 30: f"half past {hour}"}[t.minute]


def say_slot(slot: datetime) -> str:
    return f"{DAYS[slot.weekday()]} {say_date(slot, year=False)} at {say_time(slot)}"


def say_postcode(postcode: str) -> str:
    return ", ".join(" ".join(part) for part in postcode.split())


def spell(name: str) -> str:
    return ", ".join(name.upper())


def script(card: Card) -> dict[str, str]:
    """Everything this caller can say. One short clip each, so a call can go different ways."""
    p, slot = card.person, say_slot(card.slot)
    openings = (
        f"Hi, can I book a gym induction please? {slot}, if you have it.",
        f"Hello, I'd like to book a gym induction on {slot}, please.",
        f"Morning. I'm after a gym induction, ideally {slot}.",
    )
    names = (f"It's {p.name}.", f"My name's {p.name}.", f"{p.name}.")
    return {
        "opening": openings[card.number % len(openings)],
        "name": names[card.number // len(openings) % len(names)],
        "spelling": f"It's {spell(p.first_name)}. And the surname is {spell(p.last_name)}.",
        "birthday": f"It's {say_date(p.date_of_birth)}.",
        "postcode": f"It's {say_postcode(p.postcode)}.",
        "slot": f"{slot}, please.",
        "yes": "Yes, that's right.",
        "no": "No, that's not right.",
        "okay": "Okay.",
        "pardon": "Sorry, could you say that again?",
    }
