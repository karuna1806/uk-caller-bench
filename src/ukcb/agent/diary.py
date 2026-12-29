"""The fake diary: who is a member, which times are free, and who was booked.

It lives in SQLite because a booking is a real transaction: two callers must never get the same
slot. Every call starts with a fresh copy, so one call cannot change the next.
"""

from __future__ import annotations

import random
import sqlite3
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta

from .cards import Card, Person

TIMES = (time(9), time(10, 30), time(12), time(14), time(15, 30), time(17))
FIRST_DAY, LAST_DAY = date(2027, 1, 5), date(2027, 1, 29)

# Ordinary members who are nobody's twin, so the diary is not made only of traps.
OTHERS = """Oliver Bennett, Grace Chapman, Harry Coleman, Amelia Fletcher, Jack Gardner, Isla Griffin,
Noah Hawkins, Poppy Jenkins, Leo Knight, Freya Lawson, Arthur Mills, Lily Newton, Oscar Osborne,
Evie Pritchard, Theo Quinn, Daisy Rhodes, Finley Saunders, Rosie Thornton, Lucas Underwood,
Florence Vaughan, Henry Wallis, Willow Abbott, Edward Bishop, Matilda Conway, Joseph Duffy,
Eleanor Ellison, Samuel Frost, Beatrice Goodwin, Adam Holt, Charlotte Ingram"""

SCHEMA = """
CREATE TABLE person (
    id INTEGER PRIMARY KEY, first_name TEXT NOT NULL, last_name TEXT NOT NULL,
    date_of_birth TEXT NOT NULL, postcode TEXT NOT NULL
);
CREATE TABLE slot (
    id INTEGER PRIMARY KEY, starts_at TEXT NOT NULL UNIQUE,
    person_id INTEGER REFERENCES person (id)
);
CREATE TABLE booking (
    id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL REFERENCES person (id),
    slot_id INTEGER NOT NULL UNIQUE REFERENCES slot (id), call_id TEXT NOT NULL
);
"""


class SlotTaken(Exception):
    pass


class Diary:
    def __init__(self, cards: Iterable[Card], seed: int = 1):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        cards = list(cards)
        rng = random.Random(seed)
        people = [p for c in cards for p in (c.person, c.twin)] + self._others(rng)
        # Shuffled, so "take the first match" cannot be right or wrong by habit.
        rng.shuffle(people)
        rows = [
            (p.first_name, p.last_name, p.date_of_birth.isoformat(), p.postcode) for p in people
        ]
        self.db.executemany(
            "INSERT INTO person (first_name, last_name, date_of_birth, postcode) VALUES (?, ?, ?, ?)",
            rows,
        )
        wanted = {c.slot for c in cards}
        taken_by = self.db.execute("SELECT id FROM person WHERE last_name = 'Bennett'").fetchone()
        for starts_at in self._times():
            # About a third are already taken, but never one that a caller will ask for.
            busy = starts_at not in wanted and rng.random() < 0.35
            self.db.execute(
                "INSERT INTO slot (starts_at, person_id) VALUES (?, ?)",
                (starts_at.isoformat(" ", "minutes"), taken_by["id"] if busy else None),
            )

    @staticmethod
    def _others(rng: random.Random) -> list[Person]:
        def born() -> date:
            return date(1945, 1, 1) + timedelta(days=rng.randrange(22_000))

        def postcode() -> str:
            letters = "".join(rng.choices("ABDEFGHJLNPQRSTUWXYZ", k=2))  # never C I K M O V
            return f"{rng.choice(['IP', 'NR', 'CB', 'CO'])}{rng.randint(1, 30)} {rng.randint(1, 9)}{letters}"

        return [
            Person(*n.split(), born(), postcode()) for n in OTHERS.replace("\n", " ").split(", ")
        ]

    @staticmethod
    def _times() -> list[datetime]:
        days = (FIRST_DAY + timedelta(days=i) for i in range((LAST_DAY - FIRST_DAY).days + 1))
        return [datetime.combine(d, t) for d in days if d.weekday() < 5 for t in TIMES]

    def people(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM person ORDER BY id").fetchall()

    def person_id(self, person: Person) -> int:
        row = self.db.execute(
            "SELECT id FROM person WHERE first_name = ? AND last_name = ? AND date_of_birth = ?",
            (person.first_name, person.last_name, person.date_of_birth.isoformat()),
        ).fetchone()
        return row["id"]

    def slot_id(self, starts_at: datetime) -> int:
        key = (starts_at.isoformat(" ", "minutes"),)
        return self.db.execute("SELECT id FROM slot WHERE starts_at = ?", key).fetchone()["id"]

    def slot_time(self, slot_id: int) -> datetime:
        row = self.db.execute("SELECT starts_at FROM slot WHERE id = ?", (slot_id,)).fetchone()
        return datetime.fromisoformat(row["starts_at"])

    def free_slots(self, day: date) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT id, starts_at FROM slot WHERE date(starts_at) = ? AND person_id IS NULL"
            " ORDER BY starts_at",
            (day.isoformat(),),
        ).fetchall()

    def book(self, person_id: int, slot_id: int, call_id: str) -> int:
        """All or nothing. The slot is claimed only if it is still free at that moment."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            claimed = self.db.execute(
                "UPDATE slot SET person_id = ? WHERE id = ? AND person_id IS NULL",
                (person_id, slot_id),
            )
            if claimed.rowcount != 1:
                raise SlotTaken(slot_id)
            booking = self.db.execute(
                "INSERT INTO booking (person_id, slot_id, call_id) VALUES (?, ?, ?)",
                (person_id, slot_id, call_id),
            )
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")
        return 1000 + booking.lastrowid

    def bookings(self, call_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT person_id, slot_id FROM booking WHERE call_id = ? ORDER BY id", (call_id,)
        ).fetchall()
