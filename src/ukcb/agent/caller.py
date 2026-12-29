"""The caller. It listens to what the agent asks for and plays the clip that answers it.

The rules are plain code, so the same question always gets the same answer. Clips are recorded
by people, or by computer voices while we test the plumbing.

One rule matters more than it looks. When the agent reads details back, this caller can only
object to a difference it could hear. Read "Katherine Reed" to Catherine Reid and she will say
yes, because it is her name. That is true of real callers too, so reading a name back cannot
protect people whose names sound the same.
"""

from __future__ import annotations

import re
from collections import Counter

from ..score import MONTHS, Nth, dates, numbers, words
from .cards import DAYS, Card
from .names import sound

ASKS = {
    "name": r"\bname\b|who am i speaking|who('s| is) (calling|speaking)",
    "birthday": r"date of birth|birth ?day|\bborn\b|\bd\.?o\.?b\b",
    "postcode": r"post ?code",
    "slot": r"\b(when|what (day|date|time)|which (day|date|time)|(day|date) and time|another (day|time)"
    r"|different (day|time)|prefer|what works)\b",
}
CONFIRM = (
    r"is that (right|correct|ok(ay)?)|(right|correct)\s*\?|can i (just )?(check|confirm)|did i get"
)
SPELL = r"\bspell|with an? [a-z]\b|how is that spelt"
POSTCODE = re.compile(r"\b[Pp]ostcode ([A-Z0-9][A-Z0-9 ,]*[A-Z0-9])")
GREETS = r"how (can|may) i help|what can i do for you"
LEAVES = r"\bgood ?bye\b|\bbye\b"
# Capitalised words that are not somebody's name.
NOT_NAMES = {
    *(m.title() for m in MONTHS), *DAYS, "I", "I'm", "I've", "I'll", "Let", "Is", "That", "That's",
    "Thank", "Thanks", "Sorry", "Can", "Could", "Would", "Just", "So", "Okay", "Great", "Right",
    "Perfect", "And", "For", "Born", "To", "Larkmoor", "Leisure", "Centre", "Lovely", "Please",
    "The", "Your", "You", "What", "Which", "It", "Of", "Have", "Do", "Did", "Yes", "No", "Now",
    "Hello", "Hi", "Got", "Brilliant", "Alright", "Certainly", "Sure", "May", "We", "There",
}  # fmt: skip


REPEATS = 3  # how many times a caller will give the same answer before they hang up


class Caller:
    def __init__(self, card: Card, patience: int = 3, listens: bool = True):
        self.card = card
        self.patience = patience  # how many unclear questions before they hang up
        self.listens = listens  # if not, they say yes to whatever is read back
        self.given: Counter[tuple[str, ...]] = Counter()

    def answer(self, said: str) -> list[str]:
        """Which clips to play next. An empty list means the caller hangs up."""
        clips = self._choose(said)
        self.given[tuple(clips)] += 1
        return clips if self.given[tuple(clips)] <= REPEATS else []

    def _choose(self, said: str) -> list[str]:
        text = said.lower().replace("’", "'")
        if re.search(LEAVES, text):
            return []
        if re.search(GREETS, text):
            return ["opening"]
        if re.search(CONFIRM, text):
            wrong = self.mistakes(said) if self.listens else []
            return ["no", *wrong] if wrong else ["yes"]
        if re.search(SPELL, text):
            return ["spelling"]
        asked = [(m.start(), key) for key, ask in ASKS.items() if (m := re.search(ask, text))]
        if asked:
            return [key for _, key in sorted(asked)]
        if "?" not in said:
            return self._unclear("okay")
        return self._unclear("pardon")

    def _unclear(self, clip: str) -> list[str]:
        self.patience -= 1
        return [clip] if self.patience >= 0 else []

    def mistakes(self, said: str) -> list[str]:
        """Which of my details were read back wrongly, as far as I can hear?"""
        p, slot, wrong = self.card.person, self.card.slot, []
        if code := POSTCODE.search(said):
            if re.sub(r"\W", "", code[1]) != re.sub(r"\W", "", p.postcode):
                wrong.append("postcode")
            said = said.replace(code[0], "")  # or its letters would look like somebody's initials
        mine = {sound(p.first_name), sound(p.last_name), sound(p.name)}
        names = [w for w in re.findall(r"\b[A-Z][\w'’-]*", said) if w not in NOT_NAMES]
        if any(sound(n) not in mine for n in names):
            wrong.append("name")
        for day, month, year in dates(said):
            born = (p.date_of_birth.day, p.date_of_birth.month)
            if year:
                if (day, month) != born or year != p.date_of_birth.year:
                    wrong.append("birthday")
            elif (day, month) not in (born, (slot.day, slot.month)):
                wrong.append("slot")
        clock = times(said)
        if clock and (slot.hour, slot.minute) not in clock and "slot" not in wrong:
            wrong.append("slot")
        return list(dict.fromkeys(wrong))


def times(said: str) -> set[tuple[int, int]]:
    """Clock times in a sentence, as (hour, minute). Two o'clock means the afternoon, because the
    desk opens at nine."""
    found = {(int(h), int(m)) for h, m in re.findall(r"\b(\d{1,2})[:.](\d\d)\b", said)}
    t = numbers(words(re.sub(r"\b\d{1,2}[:.]\d\d\b", "", said)))
    for i, hour in enumerate(t):
        if not isinstance(hour, int) or isinstance(hour, Nth) or not 1 <= hour <= 12:
            continue
        if t[max(0, i - 2) : i] == ["half", "past"]:
            found.add((hour, 30))
        elif t[i + 1 : i + 2] in (["oclock"], ["am"], ["pm"]) or t[max(0, i - 1) : i] == ["at"]:
            found.add((hour, 0))
    if {"noon", "midday"} & set(t):
        found.add((12, 0))
    return {(h + 12 if h < 8 else h, m) for h, m in found}
