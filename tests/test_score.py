import pytest

from ukcb.data import LABELS, load_labels
from ukcb.score import (
    RIGHT,
    align,
    dates,
    load_same_sound,
    mark,
    mark_date,
    mark_name,
    word_errors,
    words,
)

SAME = load_same_sound()


def name(value, said, heard):
    m = mark_name(value, said, heard, SAME)
    return m.mark, m.heard_as


def test_words_ignores_case_accents_apostrophes_and_hyphens():
    assert words("Siân O'Brien-Smith, St. David’s!") == ["sian", "obrien", "smith", "st", "davids"]
    assert words("Saint Davids") == words("St Davids")


def test_word_errors_counts_changed_missing_and_extra_words():
    said = "make a phone call to grace".split()
    assert word_errors(said, said) == 0
    assert word_errors(said, "make a phone call to greys".split()) == 1
    assert word_errors(said, "make phone call to grace please".split()) == 2


def test_align_pairs_every_word_once():
    said, heard = "a b c d".split(), "a x c d e".split()
    assert align(said, heard) == [(0, 0), (1, 1), (2, 2), (3, 3), (None, 4)]


@pytest.mark.parametrize(
    ("value", "said", "heard", "expected"),
    [
        ("Grace", "Make a phone call to Grace", "Make a phone call to Grace.", ("right", "grace")),
        ("Grace", "Make a phone call to Grace", "Make a phone call to Greg.", ("wrong", "greg")),
        ("Grace", "Make a phone call to Grace", "Make a phone call to", ("wrong", "")),
        ("Oldbury", "saw Alisha in Oldbury", "saw Alisha in Old Bury", ("right", "old bury")),
        ("Zak", "You have emails from Zak", "You have emails from Zach", ("same_sound", "zach")),
        # The textbook sound code (Metaphone) calls these two the same. They are different places.
        ("Stratford", "from Stratford is", "from Stretford is", ("wrong", "stretford")),
        ("Leyton", "Line to Leyton from", "Line to Luton from", ("wrong", "luton")),
    ],
)
def test_names_and_places(value, said, heard, expected):
    assert name(value, said, heard) == expected


def test_an_extra_word_belongs_to_the_neighbour_that_was_misheard():
    # From the first real run: Banstead was heard perfectly, Carshalton was not.
    said = "stop at Banstead Carshalton Mitcham Eastfields Norbury"
    heard = "stop at Banstead, Cass Shelton, Mitcham Eastfields, Norbury"
    assert name("Banstead", said, heard) == ("right", "banstead")
    assert name("Carshalton", said, heard) == ("wrong", "cass shelton")
    # With no misheard neighbour, the extra word is a mistake in the name itself.
    assert name("Grace", "call Grace now", "call Grace Kelly now") == ("wrong", "grace kelly")


def test_each_name_is_judged_in_its_own_place():
    said = "Messages from Molly and Mollie"
    heard = "Messages from Mollie and Mollie"
    assert name("Molly", said, heard)[0] == "wrong"
    assert name("Mollie", said, heard)[0] == "right"


def test_grey_and_gray_are_different_people():
    assert name("Grey", "A call from Mr Grey", "A call from Mr Gray")[0] == "wrong"


@pytest.mark.parametrize(
    "text",
    ["December 26", "26 December", "26th of December", "the twenty sixth of December",
     "December the twenty-sixth", "Dec is wrong but December 26th is not"],
)  # fmt: skip
def test_one_date_written_many_ways(text):
    assert dates(text) == [(26, 12, None)]


def test_dates_with_years():
    assert dates("on March the third nineteen thirty eight") == [(3, 3, 1938)]
    assert dates("on March 3rd, 1938.") == [(3, 3, 1938)]


def test_dates_do_not_grab_nearby_numbers():
    assert dates("leaving August 10 start at 1000 pounds") == [(10, 8, None)]
    assert dates("leaving July 8 and coming back August 24 start at 250") == [
        (8, 7, None),
        (24, 8, None),
    ]
    assert dates("ten past four April the twenty eighth") == [(28, 4, None)]
    assert dates("at 4 April 28th") == [(28, 4, None)]
    assert dates("4 April nineteen thirty eight") == [(4, 4, 1938)]
    assert dates("the 4th of April 2018") == [(4, 4, 2018)]
    assert dates("you may 5 times") == [(5, 5, None)]  # known limit: "may" next to a number


def test_wrong_day_is_wrong():
    assert mark_date("August 17", "leaving August 70 and back August 28").mark == "wrong"
    assert mark_date("August 17", "leaving 17th August").mark == "right"


def test_a_perfect_answer_gets_every_label_right():
    """Catches a label with a typo, and a scoring rule that marks the truth as wrong."""
    labels, same_sound = load_labels(), load_same_sound()
    assert len(labels) > 900, f"labels are missing from {LABELS}"
    for sentence, details in labels.items():
        for d in details:
            assert mark(d, sentence, sentence, same_sound).mark == RIGHT, (d, sentence)
            assert d.type != "date" or dates(d.value), d
