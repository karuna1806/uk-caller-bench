"""A model that runs somewhere else: the sound goes out, the answers come back, the rules are the same."""

import csv

import numpy as np
import pytest
import soundfile as sf

from ukcb import data, measure, sheet
from ukcb.phone import CONDITIONS, MODEL_RATE
from ukcb.runs import read_json, read_lines

ARCHIVE = "midlands_english_female"
SAID = {
    "mif_00001_00000000001": "You have a message from Catherine",
    "mif_00001_00000000002": "Hello there, how are you",
}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """Two made-up recordings, already exported."""
    raw = tmp_path / "raw" / ARCHIVE
    raw.mkdir(parents=True)
    tone = np.sin(2 * np.pi * 1000 * np.arange(24_000) / 48_000) / 4
    for clip in SAID:
        sf.write(raw / f"{clip}.wav", tone, 48_000)
    lines = [f'x, {clip}, "{text}"\n' for clip, text in SAID.items()]
    (raw / "line_index.csv").write_text("".join(lines), "utf-8")
    monkeypatch.setattr(data, "RECORDINGS", tmp_path / "raw")
    monkeypatch.setattr(sheet, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(measure, "RUNS", tmp_path / "runs")
    sheet.export([ARCHIVE], tmp_path / "out")
    return tmp_path


def fill(folder, answer, name="answers.csv", first=("file", "heard"), encoding="utf-8"):
    """Do what somebody with their own model would do: read the first column, write the second."""
    with (folder / "out" / "answers.csv").open(encoding="utf-8", newline="") as f:
        files = [row["file"] for row in csv.DictReader(f)]
    filled = folder / name
    with filled.open("w", encoding=encoding, newline="") as f:
        rows = csv.writer(f)
        rows.writerow(first)
        rows.writerows([file, answer(file)] for file in files)
    return filled


def test_every_recording_goes_out_twice_with_a_line_for_each(folder):
    with (folder / "out" / "answers.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(SAID) * len(CONDITIONS)
    for row in rows:
        sound, rate = sf.read(folder / "out" / row["file"])
        assert rate == MODEL_RATE and len(sound) == MODEL_RATE // 2 and row["heard"] == ""


def test_the_sheet_does_not_give_the_answers_away(folder):
    text = (folder / "out" / "answers.csv").read_text("utf-8")
    assert "Catherine" not in text and "message" not in text


def test_a_filled_sheet_is_marked_like_any_other_run(folder):
    def answer(file):
        if "00002" in file:
            return "Hello there, how are you?"
        return "You have a message from " + ("Catherine" if "clean" in file else "Kathryn")

    # Saved by a spreadsheet: an invisible mark at the start, and Windows line ends.
    sheet.mark(fill(folder, answer, encoding="utf-8-sig"), "mine", "My model 2")
    kept = folder / "runs" / "mine"
    assert [m["mark"] for m in read_lines(kept / "details.jsonl")] == ["right", "same_sound"]
    config = read_json(kept / "config.json")
    assert (config["model"], config["clips"], config["archives"]) == ("My model 2", 2, [ARCHIVE])
    with pytest.raises(SystemExit, match="already a run"):
        sheet.mark(folder / "answers.csv", "mine", "My model 2")


@pytest.mark.parametrize(
    ("spoil", "says"),
    [
        (lambda t: t.replace("file,heard", "name,text"), "first line"),
        (lambda t: "".join(t.splitlines(keepends=True)[:-1]), "1 recordings have no line"),
        (lambda t: t + t.splitlines(keepends=True)[-1], "twice"),
        (lambda t: t + "midlands_english_female/clean/nobody.wav,hello\n", "no such recording"),
        (lambda t: t + "somewhere/else/entirely.wav,hello\n", "no such recording"),
        (lambda t: t + "midlands_english_female/clean/x.wav,hello, you\n", "not inside quotes"),
    ],
)
def test_a_broken_sheet_is_refused_with_a_reason(folder, spoil, says):
    filled = fill(folder, lambda file: "hello")
    filled.write_text(spoil(filled.read_text("utf-8")), "utf-8")
    with pytest.raises(SystemExit, match=says):
        sheet.mark(filled, "mine", "My model")
    assert not (folder / "runs" / "mine").exists()


def test_answers_are_never_overwritten(folder):
    with pytest.raises(SystemExit, match="may have answers"):
        sheet.export([ARCHIVE], folder / "out")
