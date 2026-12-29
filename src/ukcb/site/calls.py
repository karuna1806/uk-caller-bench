"""What the page shows about the calls: one square for each, and its story in plain words."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime

from ..agent.calls import CALLS
from ..agent.cards import DAYS, load_cards
from ..agent.changes import load
from ..agent.desk import VERSIONS
from ..agent.diary import Diary
from ..agent.judge import FALSE_SUCCESS, HONEST_FAILURE, MIXED_MESSAGE, RIGHT_BOOKING, WRONG_BOOKING
from ..agent.without import RESULTS, calls_in, total
from ..runs import read_json
from ..score import MONTHS, align, words

# The same test with a real language model in charge, and with plain rules in its place. The page
# shows the first one that has finished.
SHOWN = {"gemma4-one-wrong": "Gemma 4 12B", "rules-one-wrong": None}
CODES = {RIGHT_BOOKING: 0, HONEST_FAILURE: 1, WRONG_BOOKING: 2, MIXED_MESSAGE: 3, FALSE_SUCCESS: 4}
KINDS = {
    "spelling": "Same sound, other spelling",
    "sound": "One sound apart",
    "date": "Same name, other birthday",
    "twins": "Brothers and sisters",
}
# Why each rule does what it does. The numbers beside these come from the run.
WHY = {
    "exact": "It trusts the spelling it is given, and that spelling belongs to somebody else.",
    "sound": "No help on its own. Both twins now fit, and the closer spelling still wins.",
    "birthday": "Settles every pair with different birthdays. But when the birthday is what was "
    "misheard, it points at the twin.",
    "readback": "The caller hears the mistake and says no. But asking again only gets the same "
    "wrong detail.",
    "remember": "A no rules that person out, and only the brother or sister is left.",
    "postcode": "The name and the postcode agree, so one misheard birthday stops mattering.",
    "verbatim": "Gemma once turned “S A 1 1, 3 T W” into SA1 1TW. Now it has nothing to copy.",
    "aloud": "Gemma once told a caller “You’re booked in” when nothing was. Now the diary has the "
    "last word.",
}
SHORT = {
    "nothing": "Nothing",
    "sound": "Search by sound",
    "birthday": "The date of birth",
    "readback": "The read-back",
    "remember": "Remembering a no",
    "postcode": "The postcode",
}
AGENT, CALLER, DIARY = 0, 1, 2


def curl(text: str) -> str:
    """Typed apostrophes, turned into printed ones."""
    return text.replace("'", "’")


def day(d: date, year: bool = True) -> str:
    text = f"{d.day} {MONTHS[d.month - 1].title()}"
    return f"{text} {d.year}" if year else text


def slot(t: datetime) -> str:
    return f"{DAYS[t.weekday()]} {day(t, year=False)}, {t:%H:%M}"


def changed_words(said: str, heard: str) -> list[list]:
    """The heard sentence word by word, with the words that differ from what was said marked."""
    shown = heard.split()
    keys = ["".join(words(w)) for w in shown]
    spoken = words(said)
    same = {j for i, j in align(spoken, keys)
            if i is not None and j is not None and spoken[i] == keys[j]}  # fmt: skip
    return [[w, int(i not in same and keys[i] != "")] for i, w in enumerate(shown)]


class Teller:
    """Turns the log of a call into lines a person can read."""

    def __init__(self, diary: Diary):
        self.people = {p["id"]: p for p in diary.people()}
        self.diary = diary

    def who(self, person_id: int) -> str:
        p = self.people[person_id]
        born = day(date.fromisoformat(p["date_of_birth"]))
        return f"{p['first_name']} {p['last_name']}, born {born}"

    def looked(self, given: dict, answer: dict, caller: int) -> tuple[str, bool]:
        for_whom = " ".join(given.get(k) or "" for k in ("first_name", "last_name")).strip()
        try:
            for_whom += f", born {day(date.fromisoformat(given.get('date_of_birth', '')))}"
        except ValueError:
            pass
        if given.get("postcode"):
            for_whom += f", postcode {given['postcode']}"
        if answer["result"] == "found":
            person = answer["person_id"]
            return f"Looked for {for_whom}. Found {self.who(person)}.", person != caller
        ending = {
            "nobody found": "Nobody fits.",
            "several people fit": "Several people fit, so it needs the postcode.",
            "several people fit equally well": "Several people fit equally well.",
            "need more": "It needs the date of birth first.",
        }[answer["result"]]
        return f"Looked for {for_whom}. {ending}", False

    def booked(self, given: dict, answer: dict, caller: int) -> tuple[str, bool]:
        if answer["result"] == "booked":
            when = slot(self.diary.slot_time(given["slot_id"]))
            name = self.who(given["person_id"]).split(",")[0]
            return f"Booked {name} for {when}.", given["person_id"] != caller
        return {
            "not booked yet": "Not booked yet. The details have to be read back first.",
            "the caller said that is not them": "Refused. The caller has said that is not them.",
            "no such person or slot": "Refused. Nobody gave the model those numbers.",
            "already taken": "Refused. That time is already taken.",
        }[answer["result"]], False

    def tell(self, events: list[dict], caller: int) -> list[list]:
        """Each line is [who, words], then what was heard if it differs, or 1 if it went wrong."""
        lines, given, offered = [], {}, False
        for e in events:
            kind, content = e["kind"], e["content"]
            if kind == "said":
                lines.append([AGENT, curl(content.strip()) or "(silence)"])
            elif kind == "spoke":
                lines.append([CALLER, curl(content)])
            elif kind == "heard":
                marked = changed_words(lines[-1][1], curl(content))
                if any(changed for _, changed in marked):
                    lines[-1].append(marked)
            elif kind == "tool_call":
                given = content
            elif kind == "tool_result" and given["tool"] in ("find_person", "book"):
                explain = self.looked if given["tool"] == "find_person" else self.booked
                answer = json.loads(content)
                text, wrong = explain(given, answer, caller)
                if offered and answer["result"] == "nobody found":
                    text = text.replace("Nobody fits", "Nobody else fits")
                offered = offered or answer["result"] == "found"
                lines.append([DIARY, text, 1] if wrong else [DIARY, text])
        return lines


def missing_rules() -> dict:
    """What happened when one rule was taken away. Rules that only guard against the language
    model's own slips are left out, because plain rules make none and nothing would change."""
    results = read_json(RESULTS)
    numbers = {v.split("-", 1)[1]: i for i, v in enumerate(VERSIONS, 1)}

    def row(rule: str) -> dict:
        return {
            "name": f"{numbers[rule]}. {SHORT[rule]}" if rule in numbers else SHORT[rule],
            "one": total(results, rule, "one")[RIGHT_BOOKING],
            "two": total(results, rule, "two")[RIGHT_BOOKING],
            "wrong": total(results, rule, "one", "two", "three")[WRONG_BOOKING],
            "says_yes": total(results, rule, "one, says yes")[WRONG_BOOKING],
        }

    changed = [r for r in results if r == "nothing" or results[r] != results["nothing"]]
    return {
        "rows": {r: row(r) for r in changed},
        "one": calls_in(total(results, "nothing", "one")),
        "two": calls_in(total(results, "nothing", "two")),
        "all": calls_in(total(results, "nothing", "one", "two", "three")),
    }


def agent_section() -> dict | None:
    """Everything the page needs about the calls, or None if there is no finished run."""
    finished = [r for r in SHOWN if (CALLS / r).exists() and len(load(r)) == len(VERSIONS)]
    if not finished:
        return None
    run = finished[0]
    cards, diary = load_cards(), Diary(load_cards())
    teller, versions, told = Teller(diary), [], []
    for i, v in enumerate(load(run), 1):
        rows = {r["card"]: r for r in v["calls"]}
        events = {c.number: [e for e in v["events"] if e["card"] == c.number] for c in cards}
        count = Counter(CODES[r["outcome"]] for r in rows.values())
        rule = v["name"].split("-", 1)[1]
        versions.append(
            {
                "number": i,
                "change": v["config"]["change"],
                "why": WHY[rule],
                "right": count[0],
                "failed": count[1],
                "wrong": count[2],
                "mixed": count[3],
                "false": count[4],
            }
        )
        told.append(
            {
                "outcomes": [CODES[rows[c.number]["outcome"]] for c in cards],
                "booked": [
                    next((teller.who(diary_id(diary, c, b)) for b in rows[c.number]["booked"]), "")
                    for c in cards
                ],
                "calls": [teller.tell(events[c.number], diary.person_id(c.person)) for c in cards],
            }
        )
    people = [
        {
            "name": c.person.name,
            "born": day(c.person.date_of_birth),
            "twin": c.twin.name,
            "twinBorn": day(c.twin.date_of_birth),
            "slot": slot(c.slot),
        }
        for c in cards
    ]
    kinds = Counter(c.kind for c in cards)
    first, last = versions[0], versions[-1]
    return {
        "brain": SHOWN[run],
        "headline": f"One misheard detail in every call: from {first['wrong']} wrong bookings to "
        f"{last['wrong'] or 'none'}",
        "kinds": [{"name": KINDS[k], "count": kinds[k]} for k in KINDS],
        "versions": versions,
        "missing": missing_rules(),
        "data": {
            "cards": people,
            "versions": told,
            "groups": [kinds[k] for k in KINDS],
            "changes": [f"{v['number']}. {v['change']}" for v in versions],
        },
    }


def diary_id(diary: Diary, card, booking: dict) -> int:
    """Which person a booking went to. The twin and the caller can share a name."""
    if booking["who"] == "caller":
        return diary.person_id(card.person)
    if booking["who"] == "twin":
        return diary.person_id(card.twin)
    return next(
        p["id"]
        for p in diary.people()
        if f"{p['first_name']} {p['last_name']}" == booking["person"]
    )
