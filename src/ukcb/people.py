"""Volunteers: take in what they recorded, and forget all of it when they ask.

Each person is a random code. Nobody's real name is ever stored, asked for or needed. The
recording page works offline and sends nothing anywhere: it saves one file, and the volunteer
decides whether to pass it on.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf

from .data import DATA
from .runs import RUNS, read_json, read_lines, write_json, write_lines

PEOPLE = DATA / "people"
CODE = re.compile(r"[a-z]{3,10}-\d{3,5}")
LONGEST = 30.0  # seconds, for any one answer
BIGGEST = 200 * 1024 * 1024  # bytes, unpacked

# What the receptionist says, and what the volunteer is asked to do. They answer in their own
# words, because people reading a script are easier to hear than people talking.
QUESTIONS = {
    "opening": ("Larkmoor Leisure Centre, how can I help?",
                "Ask to book a gym induction for the day and time on your card."),
    "name": ("Could I take your full name, please?", "Give the name on your card."),
    "spelling": ("Could you spell that for me?", "Spell the first name, then the surname."),
    "birthday": ("And what's your date of birth?", "Give the date of birth on your card."),
    "postcode": ("What's your postcode?", "Give the postcode on your card."),
    "slot": ("Which day and time would you like?", "Give the day and time on your card."),
    "yes": ("Let me read that back to you. Is that right?", "It is right. Say so."),
    "no": ("Let me read that back to you. Is that right?",
           "It is wrong. Say so, but do not correct it yet."),
    "okay": ("Just a moment while I look.", "Say okay, or whatever you would say."),
    "pardon": ("(The line crackles and you miss the question.)", "Ask them to say it again."),
}  # fmt: skip


def add(path: Path) -> str:
    """Check one volunteer's file and keep it. Nothing is kept unless every part is in order."""
    with zipfile.ZipFile(path) as z:
        sizes = {i.filename: i.file_size for i in z.infolist()}
        if sum(sizes.values()) > BIGGEST:
            raise SystemExit("This file is far bigger than a set of answers should be.")
        if "about.json" not in sizes:
            raise SystemExit("This is not a file from the recording page: about.json is missing.")
        about = json.loads(z.read("about.json"))
        code = str(about.get("code", ""))
        if not CODE.fullmatch(code):
            raise SystemExit(f"{code!r} is not a volunteer code.")
        if about.get("adult") is not True or about.get("agreed") is not True:
            raise SystemExit("There is no consent in this file, so it cannot be used.")
        folder = PEOPLE / code
        if folder.exists():
            raise SystemExit(f"{code} is already here. To replace it, forget it first.")
        sounds = {}
        for card in about["cards"]:
            for key in QUESTIONS:
                name = f"{int(card)}-{key}.wav"  # names are rebuilt, never taken from the file
                if name not in sizes:
                    raise SystemExit(f"{name} is missing.")
                sounds[name] = z.read(name)
    problems = [f"{n}: {p}" for n, data in sounds.items() if (p := problem_with(data))]
    if problems:
        raise SystemExit("Ask them to record these again:\n  " + "\n  ".join(problems))
    folder.mkdir(parents=True)
    for name, data in sounds.items():
        (folder / name).write_bytes(data)
    kept = ("code", "adult", "agreed", "wording", "at", "grew_up", "accent", "device", "cards")
    write_json(folder / "about.json", {k: about.get(k) for k in kept})
    return code


def problem_with(data: bytes) -> str | None:
    try:
        sound, rate = sf.read(io.BytesIO(data), dtype="float64")
    except sf.LibsndfileError:
        return "not a sound file"
    if sound.ndim > 1:
        sound = sound.mean(axis=1)
    if rate < 16_000:
        return "recorded at too low a quality"
    if not 0.2 <= len(sound) / rate <= LONGEST:
        return f"{len(sound) / rate:.1f} seconds long"
    if np.abs(sound).max() < 0.01:
        return "silent"
    if (np.abs(sound) > 0.999).mean() > 0.01:
        return "too loud, so it crackles"
    return None


def listed() -> list[dict]:
    return [read_json(f) for f in sorted(PEOPLE.glob("*/about.json"))]


def recorded() -> list[tuple[str, int]]:
    """Every (volunteer, card) we have a full set of answers for."""
    return [(p["code"], int(card)) for p in listed() for card in p["cards"]]


def clip(code: str, card: int, key: str) -> tuple[np.ndarray, int]:
    sound, rate = sf.read(PEOPLE / code / f"{card}-{key}.wav", dtype="float64")
    return (sound if sound.ndim == 1 else sound.mean(axis=1)), rate


def forget(code: str) -> int:
    """Remove a volunteer: their sound, and every line about them in every result.

    Totals that included them are removed too, so nothing worked out from their voice is left.
    Returns how many result lines went.
    """
    if not CODE.fullmatch(code):
        raise SystemExit(f"{code!r} is not a volunteer code.")
    folder = PEOPLE / code
    gone = 0
    for file in sorted(RUNS.rglob("*.jsonl")):
        rows = read_lines(file)
        kept = [r for r in rows if code not in (r.get("speaker_id"), r.get("voice"))]
        if len(kept) < len(rows):
            gone += len(rows) - len(kept)
            write_lines(file, kept)
            (file.parent / "summary.json").unlink(missing_ok=True)
        for sound in file.parent.glob(f"audio/{code}-*"):
            sound.unlink()
    if not folder.exists() and not gone:
        raise SystemExit(f"There is nobody here called {code}.")
    if folder.exists():
        shutil.rmtree(folder)
    return gone
