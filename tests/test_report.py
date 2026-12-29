"""Totals and ranges, checked by hand-worked cases."""

import pytest

from ukcb.report import share_range, side_by_side, speaker_range, style_check, summarise, tally


def marks(people: dict[str, str], condition="clean", kind="name") -> list[dict]:
    """People and their marks in short, such as {"ann": "rrsw"}: right, right, same, wrong."""
    long = {"r": "right", "s": "same_sound", "w": "wrong"}
    return [
        {
            "clip_id": f"{who}-{i}",
            "speaker_id": who,
            "region": "Wales",
            "condition": condition,
            "type": kind,
            "expected": "Reid",
            "mark": long[m],
        }
        for who, row in people.items()
        for i, m in enumerate(row)
    ]


def test_the_range_quoted_in_the_docs():
    low, high = share_range(73, 85)
    assert (round(low, 2), round(high, 2)) == (0.77, 0.92)


@pytest.mark.parametrize("right, total", [(0, 0), (0, 5), (5, 5), (1, 1)])
def test_a_range_never_leaves_nought_to_one(right, total):
    low, high = share_range(right, total)
    assert 0 <= low < high <= 1


def test_a_few_unlike_people_say_less_than_many_answers():
    """Half the people are always right and half never are. A hundred answers sound like a lot of
    evidence, but there are only ten people, so the honest range is much wider."""
    people = {f"p{i}": (10 * (i % 2), 10) for i in range(10)}
    low, high = speaker_range(people)
    naive_low, naive_high = share_range(50, 100)
    assert low < naive_low and high > naive_high
    assert speaker_range(people) == (low, high)  # the same every time


def test_nobody_is_ranked_with_fewer_than_ten_people():
    nine = tally(marks({f"p{i}": "rrw" for i in range(9)}))
    ten = tally(marks({f"p{i}": "rrw" for i in range(10)}))
    assert (nine["can_be_ranked"], nine["range_from"]) == (False, "answers")
    assert (ten["can_be_ranked"], ten["range_from"]) == (True, "people")


def table_order(speakers: int) -> tuple[list[str], str]:
    def run(row: str) -> dict:
        everyone = {f"p{i}": row for i in range(speakers)}
        both = marks(everyone) + marks(everyone, condition="phone")
        return summarise(both, {"clean": (1, 10), "phone": (2, 10)})

    text = side_by_side({"aardvark": run("rww"), "zebra": run("rrr")})
    order = [line.split("|")[1].strip() for line in text.splitlines()[2:] if line.startswith("|")]
    return list(dict.fromkeys(order)), text


def test_a_small_test_lists_models_by_name_and_a_big_one_by_score():
    order, text = table_order(speakers=2)
    assert order == ["aardvark", "zebra"] and "Not a ranking: 2 speakers" in text
    order, text = table_order(speakers=10)
    assert order == ["zebra", "aardvark"] and "Not a ranking" not in text


def test_what_the_phone_line_broke_and_fixed():
    clean, phone = marks({"ann": "rrws"}), marks({"ann": "rwrw"}, condition="phone")
    summary = summarise(clean + phone, {"clean": (0, 1), "phone": (0, 1)})
    assert summary["changed_by_the_line"] == {
        "right_in_both": 1,
        "broken_by_phone": 1,
        "fixed_by_phone": 1,
        "not_right_in_either": 1,
    }


def test_punctuation_gives_a_model_away():
    said = "call callie murray"
    heard = ["Call Callie Murray.", "call callie murray", "Call Callie Murray"]
    rows = [{"condition": "clean", "said": said, "heard": h} for h in heard]
    assert style_check(rows)["clean"] == {
        "answers": 3,
        "end_with_punctuation": 1,
        "identical_to_transcript": 1,
    }
