"""Volunteers: what is taken in, what is refused, and proof that forgetting is complete."""

import io
import json
import zipfile

import numpy as np
import pytest
import soundfile as sf

from ukcb import people
from ukcb.agent.cards import load_cards
from ukcb.agent.voices import Volunteer, callers
from ukcb.runs import read_lines, write_json, write_lines

ABOUT = {
    "code": "wren-1234", "adult": True, "agreed": True, "wording": "I agree", "at": "2027-01-10",
    "grew_up": "Wales", "accent": "", "device": "Phone", "cards": [7, 8],
}  # fmt: skip


@pytest.fixture(autouse=True)
def elsewhere(tmp_path, monkeypatch):
    monkeypatch.setattr(people, "PEOPLE", tmp_path / "people")
    monkeypatch.setattr(people, "RUNS", tmp_path / "runs")
    return tmp_path


def tone(seconds=1.0, loudness=0.3, rate=48_000) -> bytes:
    out = io.BytesIO()
    t = np.arange(int(seconds * rate)) / rate
    sf.write(out, loudness * np.sin(2 * np.pi * 220 * t), rate, format="WAV", subtype="PCM_16")
    return out.getvalue()


def saved_file(folder, about=ABOUT, **changed):
    path = folder / "answers.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("about.json", json.dumps(about))
        for card in about["cards"]:
            for key in people.QUESTIONS:
                name = f"{card}-{key}.wav"
                if changed.get(key, b"") is not None:
                    z.writestr(name, changed.get(key) or tone())
    return path


def test_a_good_file_is_kept_and_its_voice_can_make_calls(tmp_path):
    assert people.add(saved_file(tmp_path)) == "wren-1234"
    assert people.recorded() == [("wren-1234", 7), ("wren-1234", 8)]
    calls = callers(load_cards(), "people")
    assert [(card.number, voice.name) for card, voice in calls] == [
        (7, "wren-1234"),
        (8, "wren-1234"),
    ]
    sound, rate, words = Volunteer("wren-1234").say(calls[0][0], ["name", "birthday"])
    assert len(sound) / rate == pytest.approx(2.25) and words == "(recorded: name, birthday)"


@pytest.mark.parametrize(
    ("about", "clips", "why"),
    [
        (ABOUT | {"agreed": False}, {}, "no consent"),
        (ABOUT | {"adult": None}, {}, "no consent"),
        (ABOUT | {"code": "../../etc"}, {}, "not a volunteer code"),
        (ABOUT, {"name": None}, "7-name.wav is missing"),
        (ABOUT, {"name": tone(loudness=0)}, "silent"),
        (ABOUT, {"name": tone(seconds=0.05)}, "seconds long"),
        (ABOUT, {"name": tone(rate=8_000)}, "too low a quality"),
        (ABOUT, {"name": b"not sound"}, "not a sound file"),
        (ABOUT, {"name": tone(loudness=3)}, "crackles"),
    ],
)
def test_anything_out_of_order_is_refused_and_nothing_is_kept(tmp_path, about, clips, why):
    with pytest.raises(SystemExit, match=why):
        people.add(saved_file(tmp_path, about, **clips))
    assert people.listed() == [] and not list(tmp_path.glob("people/*"))


def test_nobody_is_overwritten(tmp_path):
    people.add(saved_file(tmp_path))
    with pytest.raises(SystemExit, match="already here"):
        people.add(saved_file(tmp_path))


def test_forgetting_someone_leaves_no_trace_and_touches_nobody_else(tmp_path):
    people.add(saved_file(tmp_path))
    people.add(saved_file(tmp_path, ABOUT | {"code": "robin-9999"}))
    run = tmp_path / "runs" / "calls"
    (run / "audio").mkdir(parents=True)
    voices = ["wren-1234", "robin-9999", "wren-1234"]
    write_lines(run / "calls.jsonl", [{"card": i, "voice": v} for i, v in enumerate(voices)])
    write_lines(run / "predictions.jsonl", [{"speaker_id": v} for v in voices])
    write_json(run / "summary.json", {"calls": 3})
    for v in voices:
        (run / "audio" / f"{v}-07.wav").write_bytes(tone())

    assert people.forget("wren-1234") == 4
    left = [f for f in tmp_path.rglob("*") if f.is_file() and f.name != "answers.zip"]
    assert not any("wren-1234" in str(f) or b"wren-1234" in f.read_bytes() for f in left)
    assert people.recorded() == [("robin-9999", 7), ("robin-9999", 8)]
    assert read_lines(run / "calls.jsonl") == [{"card": 1, "voice": "robin-9999"}]
    assert not (run / "summary.json").exists(), "totals that included them must go too"
    with pytest.raises(SystemExit, match="nobody here"):
        people.forget("wren-1234")
