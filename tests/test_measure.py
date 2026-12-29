"""The numbers we publish, worked out again from the answers we publish."""

import pytest

from ukcb import measure
from ukcb.report import style_check, summarise
from ukcb.runs import RUNS, read_json, read_lines, write_lines

SPEECH_RUNS = sorted(f.parent.name for f in RUNS.glob("*/predictions.jsonl"))


def test_there_is_something_to_check():
    assert len(SPEECH_RUNS) >= 3


@pytest.mark.parametrize("run", SPEECH_RUNS)
def test_published_numbers_come_from_published_answers(run):
    """Without this, a change to the scoring rules could leave old numbers on the page."""
    folder = RUNS / run
    answers = read_lines(folder / "predictions.jsonl")
    marks, errors = measure.mark_all(answers)
    assert marks == read_lines(folder / "details.jsonl")
    summary = summarise(marks, errors) | {"style_check": style_check(answers)}
    assert summary == read_json(folder / "summary.json")


# --- The second person ------------------------------------------------------------------------------


@pytest.fixture
def two_models(tmp_path, monkeypatch):
    """Two made-up runs, with three answers that are not simply right."""
    monkeypatch.setattr(measure, "RUNS", tmp_path)
    monkeypatch.setattr(measure, "ROOT", tmp_path)
    (tmp_path / "annotations").mkdir()

    def row(said, wrote, mark, kind="name"):
        return {"type": kind, "expected": said, "heard_as": wrote, "mark": mark}

    rows = {
        "one": [row("Zak", "Zack", "same_sound"), row("Bath", "Perth", "wrong", "place")],
        "two": [
            row("Zak", "Zack", "same_sound"),
            row("Danny", "Danny", "right"),
            row("Leyton", "Luton", "wrong", "place"),
            row("the first of May", "2 May", "wrong", "date"),
        ],
    }
    for name, lines in rows.items():
        (tmp_path / name).mkdir()
        write_lines(tmp_path / name / "details.jsonl", lines)
    return tmp_path


def test_each_pair_is_shown_once_with_no_word_about_who_wrote_it(two_models, capsys):
    measure.review(["one", "two"], name=None)
    shown = capsys.readouterr().out
    assert shown.count("Zack") == 1 and "3 pairs" in shown
    assert "Danny" not in shown and "May" not in shown
    assert "one " not in shown and "two " not in shown


def test_the_checker_is_told_only_afterwards_where_they_differ_from_the_list(two_models, capsys):
    asked = []

    def ask(question):
        asked.append(question)
        return "y"

    measure.review(["one", "two"], name="Sam", ask=ask)
    assert len(asked) == 3 and not any("same" in q or "misheard" in q for q in asked)
    told = capsys.readouterr().out
    assert "agree on 1 of 3" in told
    assert "settle this one: Bath / Perth" in told and "settle this one: Zak" not in told
    saved = (two_models / "annotations" / "checks" / "sam.csv").read_text()
    assert saved.splitlines()[0] == "said,written,same_sound" and "Zak,Zack,y" in saved
