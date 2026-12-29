"""Decide whether each detail was heard right. Plain rules, no AI judge."""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .data import ROOT, Detail

SAME_SOUND = ROOT / "annotations" / "same_sound.csv"

RIGHT, SAME, WRONG = "right", "same_sound", "wrong"


@dataclass(frozen=True)
class Mark:
    mark: str
    heard_as: str


def words(text: str) -> list[str]:
    """Lower case words without accents, apostrophes or punctuation. O'Brien becomes obrien."""
    text = unicodedata.normalize("NFKD", text).lower()
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"['’‘`]", "", text)
    return ["st" if w == "saint" else w for w in re.findall(r"[a-z0-9]+", text)]


# --- Lining up two sentences ---------------------------------------------------------------


def align(said: list[str], heard: list[str]) -> list[tuple[int | None, int | None]]:
    """Pair up two word lists with the fewest changes. None means a missing or extra word."""
    n, m = len(said), len(heard)
    cost = [[i + j if i == 0 or j == 0 else 0 for j in range(m + 1)] for i in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost[i][j] = min(
                cost[i - 1][j - 1] + (said[i - 1] != heard[j - 1]),
                cost[i - 1][j] + 1,
                cost[i][j - 1] + 1,
            )
    pairs, i, j = [], n, m
    while i or j:
        if i and j and cost[i][j] == cost[i - 1][j - 1] + (said[i - 1] != heard[j - 1]):
            i, j = i - 1, j - 1
            pairs.append((i, j))
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            i -= 1
            pairs.append((i, None))
        else:
            j -= 1
            pairs.append((None, j))
    return pairs[::-1]


def word_errors(said: list[str], heard: list[str]) -> int:
    return sum(i is None or j is None or said[i] != heard[j] for i, j in align(said, heard))


def heard_in_place_of(value: list[str], said: list[str], heard: list[str]) -> list[str]:
    """The heard words that sit where the detail was said, between its two neighbours."""
    size = len(value)
    start = next(i for i in range(len(said)) if said[i : i + size] == value)
    end = start + size
    matched = {i: j for i, j in align(said, heard) if i is not None and j is not None}
    left = max((j for i, j in matched.items() if i < start), default=-1)
    right = min((j for i, j in matched.items() if i >= end), default=len(heard))
    span = heard[left + 1 : right]

    # "Banstead Carshalton" heard as "Banstead Cass Shelton": the extra word belongs to the
    # neighbour that was misheard, so Banstead itself is still right.
    def misheard(i: int) -> bool:
        return 0 <= i < len(said) and (i not in matched or said[i] != heard[matched[i]])

    if span[:size] == value and misheard(end):
        return value
    if span[-size:] == value and misheard(start - 1):
        return value
    return span


# --- Names and places ----------------------------------------------------------------------


def load_same_sound(path: Path = SAME_SOUND) -> set[frozenset[str]]:
    """Spellings a person could fairly write after hearing the name correctly."""
    pairs = set()
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            group = ["".join(words(w)) for w in row]
            pairs |= {frozenset((a, b)) for a in group for b in group if a != b}
    return pairs


def mark_name(value: str, said: str, heard: str, same_sound: set[frozenset[str]]) -> Mark:
    want = words(value)
    got = heard_in_place_of(want, words(said), words(heard))
    # Compare without spaces, so "Old Bury" still counts as Oldbury.
    a, b = "".join(want), "".join(got)
    if a == b:
        return Mark(RIGHT, " ".join(got))
    if frozenset((a, b)) in same_sound:
        return Mark(SAME, " ".join(got))
    return Mark(WRONG, " ".join(got))


# --- Dates ---------------------------------------------------------------------------------

MONTHS = [
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
]  # fmt: skip
UNITS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
ORDINALS = (
    "zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
    "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth"
).split()
NUMBER = {w: i for i, w in enumerate(UNITS)} | {w: i for i, w in enumerate(ORDINALS)}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70}
TENS |= {"eighty": 80, "ninety": 90}
NUMBER |= TENS | {"twentieth": 20, "thirtieth": 30}


class Nth(int):
    """A number said as a place in order: "eighth" or "8th", not "eight"."""


def numbers(tokens: list[str]) -> list[str | int]:
    """Turn number words and "26th" into whole numbers, joining "twenty six" into 26."""
    # Years said the long way: "two thousand and four" is 2004.
    text = re.sub(r"\b(two|2) thousand( and)?\b", "2000", " ".join(tokens))
    out: list[str | int] = []
    joinable = False
    for t in text.split():
        digits = re.fullmatch(r"(\d+)(st|nd|rd|th)?", t)
        n = int(digits[1]) if digits else NUMBER.get(t)
        if n is not None and (t in ORDINALS or t.endswith("ieth") or (digits and digits[2])):
            n = Nth(n)
        if n is None:
            out.append(t)
            joinable = False
        elif joinable and not digits and 0 < n < (20 if out[-1] == 2000 else 10):
            out[-1] = type(n)(out[-1] + n)
            joinable = False
        else:
            out.append(n)
            joinable = t in TENS or t == "2000"
    return out


def _is_day(x: str | int) -> bool:
    return isinstance(x, int) and 1 <= x <= 31


def dates(text: str) -> list[tuple[int, int, int | None]]:
    """Every (day, month, year) in the text. Year is None when it was not said."""
    t = numbers(words(text))
    found = []
    for i, w in enumerate(t):
        if w not in MONTHS:
            continue
        month = MONTHS.index(w) + 1
        before = [x for x in t[max(0, i - 2) : i] if x != "of"][-1:]
        at = i + 1 + (t[i + 1 : i + 2] == ["the"])
        after = t[at : at + 1]
        before, after = ([x for x in side if _is_day(x)] for side in (before, after))
        # "ten past four April the twenty eighth": the ordinal is the day, the four is a time.
        if before and after and isinstance(after[0], Nth) and not isinstance(before[0], Nth):
            before = []
        if before:
            day, rest = int(before[0]), i + 1
        elif after:
            day, rest = int(after[0]), at + 1
        else:
            continue
        year = None
        nxt = t[rest : rest + 2]
        if nxt and isinstance(nxt[0], int):
            if 1000 <= nxt[0] <= 2100:
                year = nxt[0]
            elif nxt[0] in (18, 19, 20) and len(nxt) == 2 and isinstance(nxt[1], int):
                year = nxt[0] * 100 + nxt[1]  # "nineteen thirty eight"
        found.append((day, month, year))
    return found


def mark_date(value: str, heard: str) -> Mark:
    want = dates(value)[0]
    got = dates(heard)
    text = "; ".join(f"{d} {MONTHS[m - 1].title()}{f' {y}' if y else ''}" for d, m, y in got)
    return Mark(RIGHT if want in got else WRONG, text)


def mark(detail: Detail, said: str, heard: str, same_sound: set[frozenset[str]]) -> Mark:
    if detail.type == "date":
        return mark_date(detail.value, heard)
    return mark_name(detail.value, said, heard, same_sound)
