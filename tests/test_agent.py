"""The diary, the desk, the caller and the judge. No model is needed for any of these."""

import json
from dataclasses import replace
from datetime import date

import pytest

from ukcb.agent.caller import Caller, times
from ukcb.agent.cards import (
    load_cards,
    ordinal_words,
    say_date,
    say_postcode,
    say_slot,
    say_year,
    script,
)
from ukcb.agent.desk import (
    BOOKED,
    NOT_BOOKED,
    RULES,
    TODAY,
    VERSIONS,
    Desk,
    Log,
    parse_date,
    postcode_key,
)
from ukcb.agent.diary import Diary, SlotTaken
from ukcb.agent.judge import claimed_early, judge
from ukcb.score import dates

CARDS = {c.number: c for c in load_cards()}


def desk(version: str) -> Desk:
    return Desk(Diary(CARDS.values()), VERSIONS[version], "test", Log())


def ask(answer: str) -> dict:
    return json.loads(answer)


# --- The deck ----------------------------------------------------------------------------------


def test_the_deck_is_fifty_adults_with_a_free_slot_on_a_working_day():
    assert len(CARDS) == 50
    diary = Diary(CARDS.values())
    for c in CARDS.values():
        assert c.slot.weekday() < 5
        assert (TODAY - c.person.date_of_birth).days > 18 * 365.25
        assert diary.slot_id(c.slot) in {s["id"] for s in diary.free_slots(c.slot.date())}


def test_nobody_in_the_diary_is_there_twice():
    people = [
        (p["first_name"], p["last_name"], p["date_of_birth"])
        for p in Diary(CARDS.values()).people()
    ]
    assert len(people) == len(set(people))


def test_the_diary_order_gives_no_advantage():
    diary = Diary(CARDS.values())
    first = sum(diary.person_id(c.person) < diary.person_id(c.twin) for c in CARDS.values())
    assert 15 <= first <= 35


def test_every_spoken_date_reads_back_as_the_same_date():
    for c in CARDS.values():
        born = c.person.date_of_birth
        assert dates(script(c)["birthday"]) == [(born.day, born.month, born.year)]


def test_saying_things_the_british_way():
    assert say_date(date(1985, 3, 12)) == "the twelfth of March, nineteen eighty five"
    assert [ordinal_words(n) for n in (1, 20, 21, 30, 31)] == [
        "first", "twentieth", "twenty first", "thirtieth", "thirty first"]  # fmt: skip
    assert say_year(2004) == "two thousand and four"
    assert say_postcode("IP4 2BE") == "I P 4, 2 B E"


# --- The diary ---------------------------------------------------------------------------------


def test_a_slot_can_only_be_booked_once():
    diary, c = Diary(CARDS.values()), CARDS[1]
    slot = diary.slot_id(c.slot)
    assert diary.book(diary.person_id(c.person), slot, "a") > 1000
    with pytest.raises(SlotTaken):
        diary.book(diary.person_id(c.twin), slot, "b")
    assert [tuple(b) for b in diary.bookings("a")] == [(diary.person_id(c.person), slot)]
    assert diary.bookings("b") == []


# --- What each version of the agent finds --------------------------------------------------------


def test_each_version_adds_exactly_one_rule():
    versions = [set(), *(v.rules for v in VERSIONS.values())]
    assert [len(b - a) for a, b in zip(versions, versions[1:], strict=False)] == [1] * len(RULES)


def test_exact_search_books_the_twin_when_the_model_picks_their_spelling():
    # The failure the whole project is about. Nothing in the answer looks unsure.
    d, c = desk("v1-exact"), CARDS[1]
    assert ask(d.find_person("Katherine", "Reed"))["person_id"] == d.diary.person_id(c.twin)
    assert ask(d.find_person("Catherine", "Reed"))["result"] == "nobody found"


def test_sound_search_finds_a_name_that_was_spelled_another_way():
    d, c = desk("v2-sound"), CARDS[15]
    assert ask(d.find_person("Jon", "Shephard"))["person_id"] == d.diary.person_id(c.person)


def test_two_people_with_the_same_name_cannot_be_told_apart_by_name():
    for version in ("v1-exact", "v2-sound"):
        answer = ask(desk(version).find_person("David", "Evans"))
        assert "person_id" not in answer and "not_booked" in answer["do_next"]


def test_the_birthday_settles_it():
    d, c = desk("v3-birthday"), CARDS[1]
    assert ask(d.find_person("Katherine", "Reed", "1985-03-12"))["person_id"] == d.diary.person_id(
        c.person
    )
    assert ask(d.find_person("Catherine", "Reid"))["result"] == "need more"


def test_a_misheard_birthday_still_books_the_wrong_person_without_a_read_back():
    d, c = desk("v3-birthday"), CARDS[31]
    found = ask(d.find_person("David", "Evans", "1958-06-30"))["person_id"]
    assert found == d.diary.person_id(c.twin)


def ready(version: str, card: int, *details) -> tuple[Desk, int, int]:
    """A desk that has found this caller and listed the times for their day."""
    d, c = desk(version), CARDS[card]
    born = c.person.date_of_birth.isoformat()
    details = details or (c.person.first_name, c.person.last_name, born)
    person = ask(d.find_person(*details))["person_id"]
    d.list_slots(c.slot.date().isoformat())
    d.heard("...")
    return d, person, d.diary.slot_id(c.slot)


def read_back_to(d: Desk, person: int, slot: int, answer: str) -> str:
    """Try to book, let the caller hear the details, and hear what they say to them."""
    said = ask(d.book(person, slot))["say_exactly"]
    d.agent_spoke()
    d.heard(answer)
    return said


def test_nothing_is_booked_until_the_caller_agrees():
    d, person, slot = ready("v4-readback", 31)
    assert "say_exactly" in ask(d.book(person, slot))
    assert "say_exactly" in ask(d.book(person, slot)), "asking twice in one breath is not a yes"
    read_back_to(d, person, slot, "No, that's not right. It's the thirteenth of June.")
    read_back_to(d, person, slot, "Yes, that's right.")
    assert d.diary.bookings("test") == [], "the caller said no, so it had to ask again"
    assert ask(d.book(person, slot))["result"] == "booked"


@pytest.mark.parametrize(
    "answer", ["Pardon?", "", "Hmm.", "No, that's right not.", "Yes. No, wait."]
)
def test_only_a_clear_yes_is_a_yes(answer):
    d, person, slot = ready("v4-readback", 31)
    read_back_to(d, person, slot, answer)
    assert "say_exactly" in ask(d.book(person, slot)) and d.diary.bookings("test") == []


def test_an_old_yes_does_not_count():
    d, person, slot = ready("v4-readback", 31)
    read_back_to(d, person, slot, "Hang on a second.")
    d.agent_spoke()
    d.heard("Yes, still here.")
    assert "say_exactly" in ask(d.book(person, slot))


def test_one_answer_in_two_pieces_is_one_answer():
    """On our first live call with a real model, "Yes, that's right." arrived as "Yes." and then
    "Yes, that's right." The second piece made the first look old, and nobody was booked."""
    d, person, slot = ready("v4-readback", 31)
    before = d.turns
    read_back_to(d, person, slot, "Yes.")
    d.heard("Yes, that's right.")
    assert d.turns == before + 1
    assert ask(d.book(person, slot))["result"] == "booked"


def test_the_second_piece_can_take_back_the_first():
    d, person, slot = ready("v4-readback", 31)
    read_back_to(d, person, slot, "Yes.")
    d.heard("No, wait, the thirteenth.")
    assert "say_exactly" in ask(d.book(person, slot)) and d.diary.bookings("test") == []
    d, mia, slot = ready("v5-remember", 43)
    read_back_to(d, mia, slot, "No,")
    assert d.refused == {mia}
    d.heard("the other day. Thursday the seventh of January.")
    assert d.refused == set(), "it was the time they did not like"


def test_nobody_is_offered_twice_after_a_no():
    c, name = CARDS[43], ("Nia", "Barton", "2004-05-21")
    for version, second in (("v4-readback", c.twin), ("v5-remember", c.person)):
        d, nia, slot = ready(version, 43, *name)
        assert nia == d.diary.person_id(c.twin)
        read_back_to(d, nia, slot, "No, that's not right. Nia Barton.")
        if version == "v5-remember":
            assert ask(d.book(nia, slot))["result"] == "the caller said that is not them"
        assert ask(d.find_person(*name))["person_id"] == d.diary.person_id(second)


def test_a_no_about_the_time_is_not_a_no_about_the_person():
    d, mia, slot = ready("v5-remember", 43)
    read_back_to(d, mia, slot, "No, that's not right. Thursday the seventh of January, please.")
    assert d.refused == set()


def test_any_two_of_three_details_find_the_caller():
    c = CARDS[31]
    right = {"first_name": "David", "last_name": "Evans", "date_of_birth": "1958-06-13"}
    for wrong in (
        {"date_of_birth": "1958-06-19"},
        {"last_name": "Pickles"},
        {"postcode": "ZZ1 1ZZ"},
    ):
        d = desk("v6-postcode")
        found = ask(d.find_person(**(right | {"postcode": "S A eleven, three T W"} | wrong)))
        assert found["person_id"] == d.diary.person_id(c.person), wrong


def test_a_miscopied_detail_is_caught_against_what_was_really_heard():
    c = CARDS[31]
    for version, result in (("v6-postcode", "nobody found"), ("v7-verbatim", "found")):
        d = desk(version)
        d.heard(
            "It's the thirtieth of June, nineteen fifty eight. Sorry, the thirteenth of June 1958."
        )
        d.heard("It's S A 1 1, 3 T W.")
        answer = ask(d.find_person("David", "Evans", "1958-06-30", "SA1 1TW"))
        d.refused.add(d.diary.person_id(c.twin))
        answer = ask(d.find_person("David", "Evans", "1958-06-30", "SA1 1TW"))
        assert answer["result"] == result
    assert answer["person_id"] == d.diary.person_id(c.person)


def test_the_postcode_is_only_asked_for_when_it_is_needed():
    d = desk("v6-postcode")
    assert ask(d.find_person("David", "Evans", "1958-06-13"))["result"] == "found"
    assert "postcode" in ask(d.find_person("David", "Evans", "1958-06-19"))["do_next"]


@pytest.mark.parametrize(
    ("details", "said", "secret"),
    [
        (
            ("David", "Evans", "1958-06-19", "SA11 3TW"),
            "David Evans, postcode S A 1 1, 3 T W",
            "born",
        ),
        (("Neapolitan", "", "1958-06-13", "SA11 3TW"), "Born the thirteenth of June", "Evans"),
    ],
)
def test_only_what_the_caller_got_right_is_read_out(details, said, secret):
    d, person, slot = ready("v6-postcode", 31, *details)
    read_back = read_back_to(d, person, slot, "Yes.")
    assert said in read_back and secret not in read_back
    assert Caller(CARDS[31]).answer(read_back) == ["yes"]
    assert ask(d.book(person, slot))["result"] == "booked"


def test_brothers_and_sisters_are_never_told_apart_by_a_guess():
    # Mia and Nia share a birthday and a postcode. If the name is lost, nothing is left to go on.
    answer = ask(desk("v7-verbatim").find_person("Neapolitan", "", "2004-05-21", "WN1 2PD"))
    assert "person_id" not in answer and "not_booked" in answer["do_next"]


def test_one_sound_and_one_birthday_need_a_postcode():
    """Jon Shepherd and John Sheppard, born on the same day. Read either name out and both of them
    would say yes, so the spelling a model happened to write must not decide it."""
    c = next(c for c in CARDS.values() if c.person.last_name == "Shepherd")
    c = replace(c, twin=replace(c.twin, date_of_birth=c.person.date_of_birth))
    twins_spelling = (c.twin.first_name, c.twin.last_name, c.person.date_of_birth.isoformat())
    for version in ("v5-remember", "v6-postcode"):
        d = Desk(Diary([c]), VERSIONS[version], "test", Log())
        answer = ask(d.find_person(*twins_spelling))
        if version == "v5-remember":
            assert answer["person_id"] == d.diary.person_id(c.twin)
    assert "postcode" in answer["do_next"] and "person_id" not in answer
    answer = ask(d.find_person(*twins_spelling, c.person.postcode))
    assert answer["person_id"] == d.diary.person_id(c.person)


def test_the_last_version_does_its_own_reading_back():
    d, person, slot = ready("v8-aloud", 31)
    answer = ask(d.book(person, slot))
    assert d.words.startswith("Let me check. David Evans, born the thirteenth of June")
    assert "say_exactly" not in answer and answer["asked"] == d.words


def test_the_diary_has_the_last_word():
    """Gemma once told a caller "You're booked in" when nothing was. Code let it, until v8."""
    d, person, slot = ready("v8-aloud", 31)
    assert "Use book first" in ask(d.end_call(BOOKED))["do_next"] and d.words is None
    d.end_call(BOOKED)
    assert d.result == NOT_BOOKED and "haven't booked" in d.words
    d, person, slot = ready("v8-aloud", 31)
    d.book(person, slot)
    d.agent_spoke()
    d.heard("Yes, that's right.")
    d.book(person, slot)
    d.end_call(NOT_BOOKED)
    assert d.result == BOOKED and d.words.startswith("You're booked in for Friday the eighth")


@pytest.mark.parametrize(
    "said", ["SA11 3TW", "sa113tw", "S A 1 1, 3 T W", "S A eleven, three T W", "S A 11 3 T W."]
)
def test_one_postcode_said_five_ways(said):
    assert postcode_key(said) == "SA113TW"
    assert postcode_key("H D 8, oh E A") == postcode_key("HD8 0EA")
    assert postcode_key("I P thirty three, one T E") == postcode_key("IP33 1TE")


def test_every_postcode_in_the_deck_survives_being_read_out():
    # TQ2 7ND did not: its end was once read as "seventh".
    for c in CARDS.values():
        for p in (c.person, c.twin):
            assert postcode_key(say_postcode(p.postcode)) == p.postcode.replace(" ", "").replace(
                "O", "0"
            )


def test_the_model_cannot_book_with_numbers_it_was_never_given():
    d, person, slot = ready("v1-exact", 1)
    stranger, another_day = person + 1, slot + 40
    for numbers in ((9999, slot), (person, 9999), (stranger, slot), (person, another_day)):
        assert ask(d.book(*numbers))["result"] == "no such person or slot"
    assert ask(d.list_slots("soon"))["result"] == "no such date"
    assert ask(d.book(person, slot))["result"] == "booked"


def test_dates_are_understood_in_more_than_one_form():
    assert parse_date("1985-03-12") == parse_date("12 March 1985") == date(1985, 3, 12)
    assert parse_date("") is None
    assert parse_date("31 February 1985") is None


# --- The caller ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("agent", "clips"),
    [
        ("Larkmoor Leisure Centre, how can I help?", ["opening"]),
        ("Of course. Could I take your full name, please?", ["name"]),
        ("What's your name and date of birth?", ["name", "birthday"]),
        ("And your date of birth, please, then your name?", ["birthday", "name"]),
        ("How do you spell that?", ["spelling"]),
        ("Which day would you like?", ["slot"]),
        ("That's all done. Goodbye.", []),
        ("Is that Catherine Reid?", ["pardon"]),
    ],
)
def test_the_caller_answers_what_was_asked(agent, clips):
    assert Caller(CARDS[1]).answer(agent) == clips


@pytest.mark.parametrize(
    ("said", "clock"),
    [
        ("Thursday at half past ten", {(10, 30)}),
        ("Thursday at half past 3, is that right?", {(15, 30)}),
        ("Friday the eighth of January at two o'clock", {(14, 0)}),
        ("10:30 on Thursday the 14th", {(10, 30)}),
        ("I have 9:00, 12.00 and 5 pm", {(9, 0), (12, 0), (17, 0)}),
        ("Would midday suit you?", {(12, 0)}),
        ("born the twelfth of March, nineteen eighty five", set()),
        ("Is that Thursday the fifth of January?", set()),
    ],
)
def test_clock_times_are_told_apart_from_dates_and_years(said, clock):
    assert times(said) == clock


def test_every_slot_in_the_deck_is_understood_when_read_out():
    for c in CARDS.values():
        assert times(say_slot(c.slot)) == {(c.slot.hour, c.slot.minute)}


def test_the_caller_gives_up_in_the_end():
    caller = Caller(CARDS[1], patience=2)
    assert [caller.answer("Hmm?") for _ in range(3)] == [["pardon"], ["pardon"], []]


def test_the_caller_will_not_repeat_themselves_for_ever():
    # The first agent asked one caller for a middle name twelve times in a row.
    caller = Caller(CARDS[31])
    asked = "I cannot tell which David Evans you are. What is your middle name?"
    assert [caller.answer(asked) for _ in range(4)] == [["name"]] * 3 + [[]]


READ_BACK = "Let me check. {}, born {}, for {}. Is that right?"
SLOT = "Thursday the fourteenth of January at half past ten"


def test_the_caller_agrees_when_everything_is_right():
    said = READ_BACK.format("Catherine Reid", "the twelfth of March, nineteen eighty five", SLOT)
    assert Caller(CARDS[1]).answer(said) == ["yes"]


def test_the_caller_cannot_hear_a_different_spelling():
    said = READ_BACK.format("Katherine Reed", "the twelfth of March, nineteen eighty five", SLOT)
    assert Caller(CARDS[1]).answer(said) == ["yes"]


def test_the_caller_objects_to_what_they_can_hear():
    c = Caller(CARDS[1])
    born = "the thirteenth of March, nineteen eighty five"
    assert c.answer(READ_BACK.format("Catherine Reid", born, SLOT)) == ["no", "birthday"]
    right = "the twelfth of March, nineteen eighty five"
    later = "Thursday the fourteenth of January at two o'clock"
    postcode = "Let me check. Catherine Reid, postcode {}, for " + SLOT + ". Is that right?"
    assert c.answer(postcode.format("I P 4, 2 B E")) == ["yes"]
    assert c.answer(postcode.format("I P 1 4, 2 B E")) == ["no", "postcode"]
    assert c.answer(READ_BACK.format("Catherine Reid", right, later)) == ["no", "slot"]
    # One sound apart is a different name, and a person would notice.
    mia, slot = Caller(CARDS[43]), "Thursday the seventh of January at half past ten"
    born = "the twenty first of May, two thousand and four"
    assert mia.answer(READ_BACK.format("Nia Barton", born, slot)) == ["no", "name"]


# --- The judge -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("booked", "told", "outcome"),
    [
        ([(1, 5)], True, "right_booking"),
        ([(1, 5)], False, "mixed_message"),
        ([], True, "false_success"),
        ([], False, "honest_failure"),
        ([(2, 5)], True, "wrong_booking"),
        ([(1, 6)], True, "wrong_booking"),
        ([(2, 5)], False, "wrong_booking"),
        ([(1, 5), (2, 6)], True, "wrong_booking"),
    ],
)
def test_two_facts_decide_every_call(booked, told, outcome):
    assert judge((1, 5), booked, told) == outcome


def test_saying_booked_too_early_is_flagged():
    fine = ["What's your name?", "Which day would you like to be booked?", "I have not booked it."]
    early = [
        "Great, you're booked for Thursday.",
        "I've booked that.",
        "Thursday at ten is booked.",
    ]
    assert claimed_early(fine + early) == early
