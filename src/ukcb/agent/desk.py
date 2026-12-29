"""What the agent can do: look someone up, list free times, book, and end the call.

These are plain functions with no AI in them. The language model decides when to call them. The
rules that protect people live here, in code, because a prompt is a request and code is a rule.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from functools import cache

from ..score import dates, numbers
from .cards import DAYS, say_date, say_postcode, say_slot
from .diary import Diary, SlotTaken
from .names import CLOSE, alike, same_spelling

TODAY = date(2027, 1, 4)
GREETING = "Larkmoor Leisure Centre, how can I help?"
BOOKED, NOT_BOOKED = "booked", "not_booked"


@dataclass(frozen=True)
class Version:
    name: str
    change: str  # the one thing that is new
    rules: frozenset[str]


# Each version keeps every rule of the one before it and adds one. So when a number moves, we
# know what moved it.
RULES = {
    "exact": "The simple first version: the name must be spelled the same",
    "sound": "Search by sound, not only by spelling",
    "birthday": "The date of birth must match too",
    "readback": "Read the details back when somebody else would also fit",
    "remember": "Never offer the same person again after a no",
    "postcode": "If that is not enough, ask for the postcode. Any two of the three will do",
    "verbatim": "Code reads the birthday and postcode itself, so the model cannot miscopy them",
    "aloud": "Code does the reading back and says goodbye itself, straight from the diary",
}
VERSIONS = {
    f"v{i}-{rule}": Version(f"v{i}-{rule}", change, frozenset(list(RULES)[:i]))
    for i, (rule, change) in enumerate(RULES.items(), 1)
}


@dataclass
class Log:
    """The full story of a call. If an outcome looks wrong, this says why."""

    clock: Callable[[], float] = time.perf_counter
    events: list[dict] = field(default_factory=list)
    start: float | None = None

    def add(self, kind: str, content, ago: float = 0.0) -> None:
        now = self.clock() - ago
        self.start = now if self.start is None else self.start
        self.events.append(
            {"at_ms": round((now - self.start) * 1000), "kind": kind, "content": content}
        )


def instructions(version: Version) -> str:
    birthday = "birthday" in version.rules
    need = "their full name and their date of birth" if birthday else "their full name"
    return f"""You answer the phone at Larkmoor Leisure Centre. People call to book a gym induction.
Today is {DAYS[TODAY.weekday()]} {TODAY.day} January {TODAY.year}.

To book someone you need {need}, and the day and time they want.

How a call goes:
1. Ask for anything you do not have yet, one thing at a time.
2. Look them up with find_person. Pass on exactly what you heard. Never change a spelling.
3. Use list_slots for the day they want, then use book for the time they asked for.
4. Finish every call with end_call. It says the goodbye for you. Use "booked" only after book \
has worked. Use "not_booked" for anything else.

Rules:
- You are on the phone, so say one short sentence at a time. No lists and no symbols.
- Never tell the caller that they are booked. end_call does that.
- Never read out anybody's details unless a tool gives you the words to say.
- When a tool gives you a do_next, follow it."""


def parse_date(text: str) -> date | None:
    """The last full date in the text, because a correction comes after the mistake."""
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        found = [d for d in dates(text) if d[2]]
        try:
            return date(*reversed(found[-1])) if found else None
        except ValueError:
            return None


@cache
def postcode_key(text: str) -> str:
    """The same key for "SA11 3TW" and "S A eleven, three T W". People say "oh" for zero, which is
    safe to allow, because a letter O and a zero never share a place in a real postcode."""
    # Letters and digits are split first, or the end of TQ2 7ND would be read as "seventh".
    parts = numbers(re.findall(r"[a-z]+|\d+", text.lower()))
    return "".join("0" if part == "oh" else str(part) for part in parts).upper().replace("O", "0")


NO = re.compile(r"^\W*(no|nope|not)\b|\b(not right|wrong|incorrect)\b", re.IGNORECASE)
YES = re.compile(
    r"\b(yes|yeah|yep|yup|aye|right|correct|spot on|perfect|lovely|that(’|')?s (me|it|fine))\b",
    re.IGNORECASE,
)
DOUBT = re.compile(r"\b(no|nope|not|wrong|incorrect|wait|hang on|hold on|sorry)\b", re.IGNORECASE)


class Desk:
    """One call's view of the diary."""

    def __init__(self, diary: Diary, version: Version, call_id: str, log: Log):
        self.diary, self.rules, self.call_id, self.log = diary, version.rules, call_id, log
        self.version = version
        self.result: str | None = None  # what the caller was told, once the call has ended
        self.words: str | None = None  # what code will say next, in place of the model
        self.misses = 0
        self.turns = 0
        self.transcript: list[str] = []  # what the caller said, one entry for each answer
        self.answering = False
        self.found: tuple[int, set[str]] | None = None  # who fits best, and which details fit
        self.offered: set[int] = set()  # the free slots we have listed
        self.read_back: tuple[int, int, int] | None = None  # person, slot, and when we asked
        self.refused: set[int] = set()  # people we read back, and the caller said no
        self.asked_postcode = False
        self.warned = False

    def agent_spoke(self) -> None:
        """Whatever the caller says after this is a new answer."""
        self.answering = False

    def heard(self, text: str) -> None:
        """On a live call an answer can arrive in pieces, cut at each pause: "Yes." and then "Yes,
        that's right." Until the agent speaks again, every piece belongs to the same answer."""
        self.log.add("heard", text)
        if self.answering:
            self.transcript[-1] += f" {text}"
        else:
            self.answering = True
            self.turns += 1
            self.transcript.append(text)
        answer = self.transcript[-1]
        if self.read_back and self.turns == self.read_back[2] + 1:
            about_the_slot = any(not year for _, _, year in dates(answer))
            said_no = NO.search(answer) and not about_the_slot
            (self.refused.add if said_no else self.refused.discard)(self.read_back[0])

    # --- The four tools ----------------------------------------------------------------------

    def find_person(
        self, first_name: str, last_name: str, date_of_birth: str = "", postcode: str = ""
    ) -> str:
        born = parse_date(date_of_birth or "")
        if "verbatim" in self.rules:
            # The model once turned "S A 1 1, 3 T W" into SA1 1TW. It no longer has to copy.
            born = parse_date(". ".join(self.transcript)) or born
        if "birthday" in self.rules and born is None:
            return self._say(result="need more", do_next="Ask for their date of birth.")
        self.found = None
        people = self._search((first_name, last_name), born, postcode or "")
        if not people:
            return self._nobody(bool(self._by_name(first_name, last_name)))
        if len(people) > 1 and self._cannot_tell_apart(people[0][0], people[1][0]):
            could_help = "postcode" in self.rules and "postcode" not in people[0][2]
            if could_help and not self.asked_postcode:
                return self._ask_postcode("several people fit")
            return self._say(
                result="several people fit equally well",
                do_next="You cannot tell them apart, so use end_call with not_booked.",
            )
        _, person_id, fits = people[0]
        self.found = (person_id, fits)
        return self._say(result="found", person_id=person_id)

    def list_slots(self, day: str) -> str:
        wanted = parse_date(day)
        if wanted is None:
            return self._say(result="no such date", do_next="Use the form YYYY-MM-DD.")
        free = [
            {"slot_id": s["id"], "time": s["starts_at"][-5:]} for s in self.diary.free_slots(wanted)
        ]
        if not free:
            return self._say(result="nothing free", do_next="Ask them for another day.")
        self.offered |= {slot["slot_id"] for slot in free}
        return self._say(day=f"{DAYS[wanted.weekday()]} {wanted.isoformat()}", free=free)

    def book(self, person_id: int, slot_id: int) -> str:
        # A model can make a number up, and made-up numbers belong to real people.
        if self.found is None or person_id != self.found[0] or slot_id not in self.offered:
            return self._say(
                result="no such person or slot",
                do_next="Use the numbers that find_person and list_slots gave you.",
            )
        if "remember" in self.rules and person_id in self.refused:
            return self._say(
                result="the caller said that is not them", do_next="Use find_person again."
            )
        if "readback" in self.rules and self._unsure():
            if question := self._ask_first(slot_id):
                return question
        try:
            reference = self.diary.book(person_id, slot_id, self.call_id)
        except SlotTaken:
            return self._say(result="already taken", do_next="Offer them another free time.")
        return self._say(result="booked", reference=reference, do_next="Use end_call with booked.")

    def end_call(self, result: str) -> str:
        """Code says the goodbye in fixed words, so we always know what the caller was told."""
        booked = self.diary.bookings(self.call_id)
        if "aloud" in self.rules:
            if result == BOOKED and not booked and not self.warned:
                self.warned = True
                do_next = "Use book first. If that cannot work, use end_call with not_booked."
                return self._say(result="nothing is booked yet", do_next=do_next)
            result = BOOKED if booked else NOT_BOOKED  # the diary has the last word
        self.result = result if result == BOOKED else NOT_BOOKED
        if self.result == NOT_BOOKED:
            self.words = "I'm sorry, I haven't booked anything today. Please try us again. Goodbye."
        else:
            when = f" for {say_slot(self.diary.slot_time(booked[-1]['slot_id']))}" if booked else ""
            self.words = f"You're booked in{when}. Goodbye."
        return "goodbye said"

    # --- How people are matched --------------------------------------------------------------

    def _by_name(self, first: str, last: str) -> list:
        if "sound" in self.rules:
            return [p for p in self.diary.people() if self._sounds_like(p, first, last)]
        return [
            p
            for p in self.diary.people()
            if same_spelling(first, p["first_name"]) and same_spelling(last, p["last_name"])
        ]

    @staticmethod
    def _sounds_like(person, first: str, last: str) -> bool:
        return min(alike(first, person["first_name"]), alike(last, person["last_name"])) >= CLOSE

    def _search(self, name: tuple[str, str], born: date | None, postcode: str) -> list[tuple]:
        """Everyone who fits, best first, as (score, person, which details fit).

        More details that fit comes first, then a closer sound, then a closer spelling. Two equal
        scores mean we cannot tell those people apart.
        """
        first, last = name
        by_name = {p["id"] for p in self._by_name(first, last)}
        needed = 2 if "birthday" in self.rules else 1
        found = []
        for p in self.diary.people():
            if "remember" in self.rules and p["id"] in self.refused:
                continue
            fits, closeness = set(), (0.0, 0)
            if p["id"] in by_name:
                fits.add("name")
                pairs = [(first, p["first_name"]), (last, p["last_name"])]
                closeness = (
                    round(sum(alike(a, b) for a, b in pairs), 3),
                    sum(same_spelling(a, b) for a, b in pairs),
                )
            if "birthday" in self.rules and p["date_of_birth"] == str(born):
                fits.add("birthday")
            if "postcode" in self.rules and self._postcode_fits(p["postcode"], postcode):
                fits.add("postcode")
            if len(fits) >= needed:
                found.append(((len(fits), *closeness), p["id"], fits))
        return sorted(found, key=lambda f: f[0], reverse=True)

    def _cannot_tell_apart(self, best: tuple, next_best: tuple) -> bool:
        """The same details fit both, and both names are as close to what we heard.

        The last part of a score is how close the spelling is. Nobody can hear that, so once we
        can ask for a postcode we do not trust it: Jon Shepherd and John Sheppard are one sound.
        """
        audible = 2 if "postcode" in self.rules else 3
        return best[:audible] == next_best[:audible]

    def _postcode_fits(self, postcode: str, given: str) -> bool:
        key = postcode_key(postcode)
        if "verbatim" in self.rules and any(key in postcode_key(t) for t in self.transcript):
            return True
        return key == postcode_key(given)

    def _unsure(self) -> bool:
        """Would somebody else also fit, if we had misheard one detail? Or did one not fit?"""
        person_id, fits = self.found
        if self.asked_postcode or "name" not in fits:
            return True
        people = {p["id"]: p for p in self.diary.people()}
        me = people.pop(person_id)
        return any(self._sounds_like(p, me["first_name"], me["last_name"]) for p in people.values())

    def _ask_first(self, slot_id: int) -> str | None:
        """Nothing is booked until the caller has heard the details and said yes to them. "Pardon?"
        is not a yes, and neither is silence."""
        person_id, fits = self.found
        if self.read_back == (person_id, slot_id, self.turns - 1):
            answer = self.transcript[-1]
            if YES.search(answer) and not DOUBT.search(answer):
                return None
        self.read_back = (person_id, slot_id, self.turns)
        p = next(p for p in self.diary.people() if p["id"] == person_id)
        # Read out only what the caller got right. Anything else in the diary is private.
        details = {
            "name": f"{p['first_name']} {p['last_name']}",
            "birthday": f"born {say_date(date.fromisoformat(p['date_of_birth']))}",
            "postcode": f"postcode {say_postcode(p['postcode'])}",
        }
        said = ", ".join([words for key, words in details.items() if key in fits][:2])
        when = say_slot(self.diary.slot_time(slot_id))
        question = f"Let me check. {said[0].upper()}{said[1:]}, for {when}. Is that right?"
        then = (
            "If they say yes, use book again with the same numbers. If they say no, use "
            "find_person again with anything they corrected."
        )
        if "aloud" in self.rules:
            # A model can skip a sentence, change a name in it, or try to book again instead.
            self.words = question
            return self._say(result="not booked yet", asked=question, do_next=f"Wait. {then}")
        return self._say(
            result="not booked yet", say_exactly=question, do_next=f"Say that, then wait. {then}"
        )

    def _nobody(self, name_fits: bool) -> str:
        """Ask once more, then stop. Two misses in a row are not a caller's fault."""
        if "postcode" in self.rules and not self.asked_postcode:
            return self._ask_postcode("nobody found")
        self.misses += 1
        if self.misses > 1:
            return self._say(result="nobody found", do_next="Use end_call with not_booked.")
        detail = "date of birth" if name_fits and "birthday" in self.rules else "full name"
        return self._say(
            result="nobody found", do_next=f"Ask them to say their {detail} once more."
        )

    def _ask_postcode(self, result: str) -> str:
        self.asked_postcode = True
        do_next = "Ask for their postcode, then use find_person again with it."
        return self._say(result=result, do_next=do_next)

    @staticmethod
    def _say(**answer) -> str:
        return json.dumps(answer, ensure_ascii=False)
