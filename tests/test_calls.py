"""Whole calls, from greeting to outcome. A stand-in plays the language model, so all 50 callers
take about a second and need no download."""

import asyncio
import random
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta
from functools import cache
from itertools import combinations

import pytest

from ukcb.agent.calls import CALLS, percentile, quick_call, summarise
from ukcb.agent.cards import DETAILS, Card, Person, heard_as, load_cards, misheard
from ukcb.agent.desk import VERSIONS, Version
from ukcb.agent.diary import Diary
from ukcb.agent.stand_in import StandIn
from ukcb.agent.voices import NoVoice
from ukcb.agent.without import RESULTS, make_calls, total
from ukcb.runs import read_json, read_lines

CARDS = {c.number: c for c in load_cards()}
LAST = list(VERSIONS)[-1]


def call(card, version, brain=None, ears="perfect"):
    return asyncio.run(quick_call(CARDS[card], version, NoVoice(), ears, brain or StandIn()))


def all_at_once(deck, version, ears):
    async def everyone():
        jobs = (quick_call(c, version, NoVoice(), ears, StandIn(), deck) for c in deck)
        return await asyncio.gather(*jobs)

    return asyncio.run(everyone())


@cache
def played(version, ears) -> list:
    return all_at_once(list(CARDS.values()), version, ears)


def outcomes(version, ears) -> dict[int, str]:
    return {c.card.number: c.result()["outcome"] for c in played(version, ears)}


def kinds(version, ears, outcome) -> Counter:
    return Counter(CARDS[n].kind for n, o in outcomes(version, ears).items() if o == outcome)


# --- When every word is heard right ----------------------------------------------------------------


@pytest.mark.parametrize("version", VERSIONS)
def test_nobody_is_booked_wrongly_when_every_word_is_right(version):
    assert not kinds(version, "perfect", "wrong_booking")


def test_every_caller_gets_their_booking_once_the_birthday_is_used():
    for version in list(VERSIONS)[2:]:
        assert set(outcomes(version, "perfect").values()) == {"right_booking"}


def test_the_log_tells_the_whole_story():
    events = call(1, LAST).desk.log.events
    assert events[0]["content"] == "Larkmoor Leisure Centre, how can I help?"
    assert events[-1]["kind"] == "said" and events[-1]["content"].endswith("Goodbye.")
    assert {e["kind"] for e in events} == {"said", "spoke", "heard", "tool_call", "tool_result"}


# --- When one detail in every call is written down as the twin's -----------------------------------


def test_only_the_detail_that_separates_the_twins_is_misheard():
    for c in CARDS.values():
        wrong = misheard(c).person
        assert (wrong.name, wrong.date_of_birth) != (c.person.name, c.person.date_of_birth)
        assert wrong.name == c.person.name or wrong.date_of_birth == c.person.date_of_birth
        assert wrong.name == c.twin.name


def test_a_name_alone_books_the_twin():
    for version in ("v1-exact", "v2-sound"):
        everyone = Counter(c.kind for c in CARDS.values())
        assert kinds(version, "one-wrong", "wrong_booking") == everyone - Counter(date=50)


def test_a_birthday_saves_everyone_whose_twin_has_another_birthday():
    assert set(kinds("v3-birthday", "one-wrong", "wrong_booking")) == {"date", "twins"}


def test_reading_back_turns_wrong_bookings_into_honest_failures():
    for version in list(VERSIONS)[3:]:
        assert not kinds(version, "one-wrong", "wrong_booking")
    assert kinds("v4-readback", "one-wrong", "honest_failure") == Counter(date=12, twins=8)
    assert kinds("v5-remember", "one-wrong", "honest_failure") == Counter(date=12)


def test_the_last_version_books_everyone_in_spite_of_one_wrong_detail():
    """The promise this agent makes. If a change ever breaks it, this test stops the change."""
    assert set(outcomes(LAST, "one-wrong").values()) == {"right_booking"}


def test_whatever_is_misheard_nobody_else_is_booked():
    """Every mix of the twin's name, birthday and postcode. The caller may go away with nothing,
    but the twin never gets their booking."""

    for details in (mix for n in (2, 3) for mix in combinations(DETAILS, n)):
        calls = all_at_once(
            list(CARDS.values()), LAST, lambda card, d=details: heard_as(card, card.twin, *d)
        )
        assert {c.result()["outcome"] for c in calls} <= {"right_booking", "honest_failure"}, (
            details
        )


@pytest.mark.parametrize(
    ("rule", "part", "way"),
    [
        (None, "one", "postcode: twin"),
        (None, "two", "name: twin, postcode: nonsense"),
        ("sound", "two", "name: twin, postcode: nonsense"),
        ("readback", "one", "birthday: twin"),
        (None, "one, says yes", "birthday: twin"),
    ],
)
def test_the_table_of_missing_rules_comes_out_the_same_again(rule, part, way):
    """A few of its boxes. All of them take about a minute: ukcb rules."""
    published = read_json(RESULTS)[rule or "nothing"][part][way]
    assert make_calls(rule, part, way) == {way: published}


def test_only_the_read_back_stands_between_a_caller_and_a_wrong_booking():
    results = read_json(RESULTS)

    def wrong(rule, *parts):
        return total(results, rule, *parts)["wrong_booking"]

    assert {r for r in results if wrong(r, "one", "two", "three")} == {"readback"}
    # And it only works on somebody who listens.
    assert wrong("nothing", "one, says yes") == wrong("readback", "one") > 0


def test_reading_back_a_name_alone_is_not_enough():
    """Read "Katherine Reed" to Catherine Reid and she says yes, because the two sound the same."""
    agent = Version("name-only", "", frozenset({"exact", "readback"}))
    calls = all_at_once([c for c in CARDS.values() if c.kind == "spelling"], agent, "one-wrong")
    assert sum(c.result()["outcome"] == "wrong_booking" for c in calls) == 14


def test_what_the_page_says_about_searching_by_sound():
    results = read_json(RESULTS)

    def right(rule, part):
        return total(results, rule, part)["right_booking"]

    assert right("sound", "one") == right("nothing", "one")
    assert right("sound", "two") == 0 < right("nothing", "two")


# --- Callers nobody has looked at --------------------------------------------------------------------


def strangers(how_many: int, seed: int) -> list[Card]:
    """New callers, made by mixing the deck's names with new birthdays, postcodes and times.

    The rules were written while looking at the 50 cards. These people check that the rules
    learned the problem and not the cards.
    """
    rng, made, taken = random.Random(seed), [], set()
    cards = list(CARDS.values())

    def birthday() -> date:
        return date(1940, 1, 1) + timedelta(days=rng.randrange(24_000))

    def postcode() -> str:
        letters = "".join(rng.choices("ABDEFGHJLNPQRSTUWXYZ", k=2))
        return f"{rng.choice(['L', 'TQ', 'EH', 'HD'])}{rng.randint(1, 39)} {rng.randint(0, 9)}{letters}"

    while len(made) < how_many:
        pair = rng.choice(cards)
        if pair.kind in ("date", "twins"):  # one first name or two, and a new surname for both
            names = [
                (p.first_name, rng.choice(cards).twin.last_name) for p in (pair.person, pair.twin)
            ]
            names[1] = (names[1][0], names[0][1])
        else:
            names = [(p.first_name, p.last_name) for p in (pair.person, pair.twin)]
        me = Person(*names[0], birthday(), postcode())
        twin = Person(*names[1], birthday(), postcode())
        if pair.kind == "twins":
            twin = replace(me, first_name=names[1][0])
        if {(p.name, p.date_of_birth) for p in (me, twin)} & taken:
            continue
        taken |= {(p.name, p.date_of_birth) for p in (me, twin)}
        made.append(Card(len(made) + 1, pair.kind, me, twin, rng.choice(Diary._times())))
    return made


def test_the_promise_holds_for_300_callers_nobody_has_looked_at():
    calls = all_at_once(strangers(300, seed=11), LAST, "one-wrong")
    ended = Counter(c.result()["outcome"] for c in calls)
    assert ended["wrong_booking"] == ended["false_success"] == ended["mixed_message"] == 0
    assert ended["right_booking"] >= 285, ended


# --- When the language model itself misbehaves -----------------------------------------------------


def test_a_brain_that_miscopies_a_postcode_no_longer_costs_the_caller_their_booking():
    ends = {
        v: call(31, v, StandIn(miscopies=True), "one-wrong").result()["outcome"] for v in VERSIONS
    }
    assert ends["v6-postcode"] == "honest_failure" and ends["v7-verbatim"] == "right_booking"


def test_a_brain_that_lies_is_caught_by_the_diary():
    done = call(1, "v7-verbatim", brain=StandIn(lies=True)).result()
    assert done["outcome"] == "false_success" and done["booked"] == []


def test_a_brain_that_lies_can_no_longer_fool_the_caller():
    done = call(1, "v8-aloud", brain=StandIn(lies=True))
    assert done.result()["outcome"] == "honest_failure"
    assert "haven't booked" in done.desk.log.events[-1]["content"]


def test_a_brain_that_will_not_read_the_details_back_no_longer_has_to():
    ends = {
        v: call(1, v, StandIn(pushes=True)).result()["outcome"] for v in ("v7-verbatim", "v8-aloud")
    }
    assert ends == {"v7-verbatim": "honest_failure", "v8-aloud": "right_booking"}


def test_a_brain_that_speaks_too_soon_is_flagged_but_not_marked_down():
    done = call(1, "v1-exact", brain=StandIn(blurts="Lovely, you're all booked in.")).result()
    assert done["claimed_early"] and done["outcome"] == "right_booking"


# --- The published calls ---------------------------------------------------------------------------


@pytest.mark.parametrize("ears", ["perfect", "one-wrong"])
@pytest.mark.parametrize("version", VERSIONS)
def test_the_published_calls_play_out_the_same_again(version, ears):
    """All 800 of them, word for word. Only the clock is allowed to differ."""
    folder = CALLS / f"rules-{ears}" / version
    published = read_lines(folder / "calls.jsonl")
    assert [r | {"seconds": 0} for r in published] == [
        c.result() | {"seconds": 0} for c in played(version, ears)
    ]
    stories = [(e["card"], e["kind"], e["content"]) for e in read_lines(folder / "events.jsonl")]
    assert stories == [
        (c.card.number, e["kind"], e["content"])
        for c in played(version, ears)
        for e in c.desk.log.events
    ]


# --- Adding up -------------------------------------------------------------------------------------


def test_calls_do_not_affect_each_other():
    assert [call(1, "v1-exact").result()["outcome"] for _ in range(2)] == ["right_booking"] * 2


def test_the_summary_adds_up():
    rows = [call(n, "v1-exact").result() for n in (1, 31)]
    s = summarise(rows)
    assert s["outcomes"]["right_booking"] == 1 and s["outcomes"]["honest_failure"] == 1
    assert sum(s["outcomes"].values()) == s["calls"] == 2
    assert percentile([3, 1, 2], 0.5) == 2 and percentile(list(range(101)), 0.95) == 95
