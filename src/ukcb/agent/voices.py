"""The caller's voice: a volunteer's own recordings, or a computer voice for rehearsals.

A run made with computer voices is a rehearsal. It shows that the system works and never counts
as a score. The Mac's voices are also licensed for personal use only, so that sound stays on the
machine and is never put in the repo or on the website.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from .. import people
from ..data import DATA
from .cards import Card, script

RATE = 48_000
CALLERS = ("Daniel", "Moira", "Shelley (English (UK))", "Reed (English (UK))",
           "Sandy (English (UK))", "Eddy (English (UK))", "Flo (English (UK))",
           "Rocko (English (UK))", "Grandma (English (UK))", "Grandpa (English (UK))")  # fmt: skip


def clip_path(text: str, voice: str) -> Path:
    mark = hashlib.sha256(text.encode()).hexdigest()[:16]
    return DATA / "rehearsals" / "clips" / voice.split()[0].lower() / f"{mark}.wav"


def speak(text: str, voice: str) -> np.ndarray:
    """The same words in the same voice are made once and kept."""
    path = clip_path(text, voice)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        form = ["--file-format=WAVE", f"--data-format=LEI16@{RATE}"]
        subprocess.run(["say", "-v", voice, "-o", str(path), *form, text], check=True)
    return sf.read(path, dtype="float64")[0]


class ComputerVoice:
    def __init__(self, name: str):
        self.name = name

    def say(self, card: Card, clips: list[str]) -> tuple[np.ndarray, int, str]:
        """The sound, its sample rate, and the words in it."""
        lines = script(card)
        text = " ".join(lines[c] for c in clips)
        return speak(text, self.name), RATE, text


class NoVoice:
    """For runs that hand the agent text. Nothing is spoken, so any machine can do it."""

    name = "none"

    def say(self, card: Card, clips: list[str]) -> tuple[None, int, str]:
        lines = script(card)
        return None, 0, " ".join(lines[c] for c in clips)


class Volunteer:
    PAUSE = 0.25  # seconds between two answers given in one breath

    def __init__(self, code: str):
        self.name = code

    def say(self, card: Card, clips: list[str]) -> tuple[np.ndarray, int, str]:
        """People answer in their own words, so all we can write down is which answers they gave."""
        parts = []
        for clip in clips:
            sound, rate = people.clip(self.name, card.number, clip)
            parts += [sound, np.zeros(int(self.PAUSE * rate))]
        return np.concatenate(parts[:-1]), rate, f"(recorded: {', '.join(clips)})"


def callers(deck: list[Card], kind: str) -> list[tuple[Card, object]]:
    """Who makes which call. Every recording a volunteer gave us is used once."""
    if kind == "people":
        cards = {c.number: c for c in deck}
        return [(cards[n], Volunteer(code)) for code, n in people.recorded() if n in cards]
    if kind == "none":
        return [(c, NoVoice()) for c in deck]
    return [(c, ComputerVoice(CALLERS[(c.number - 1) % len(CALLERS)])) for c in deck]
