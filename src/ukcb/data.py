"""Find the recordings and the labels that go with them."""

from __future__ import annotations

import csv
import os
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("UKCB_DATA", ROOT / "data"))  # sound and models, never committed
RECORDINGS = DATA / "raw" / "slr83"
LABELS = ROOT / "annotations" / "details.csv"

# SLR83 file names start with a code such as "mif": region (mi), then voice (f).
REGIONS = {
    "ir": "Ireland",
    "mi": "Midlands",
    "no": "Northern England",
    "sc": "Scotland",
    "so": "Southern England",
    "we": "Wales",
}


@dataclass(frozen=True)
class Detail:
    type: str  # "name", "place" or "date"
    value: str  # exactly as it is written in the sentence


@dataclass(frozen=True)
class Clip:
    clip_id: str
    speaker_id: str
    region: str
    text: str
    path: Path
    details: tuple[Detail, ...]


def load_labels(path: Path = LABELS) -> dict[str, tuple[Detail, ...]]:
    """Labels are kept per sentence, so one label covers everyone who read that sentence."""
    by_sentence: dict[str, list[Detail]] = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            by_sentence[row["sentence"]].append(Detail(row["type"], row["value"]))
    return {sentence: tuple(details) for sentence, details in by_sentence.items()}


def load_clips(archive: str) -> list[Clip]:
    """Every recording in one SLR83 archive, for example "midlands_english_female"."""
    folder = RECORDINGS / archive
    labels = load_labels()
    clips = []
    with (folder / "line_index.csv").open(encoding="utf-8", newline="") as f:
        for _, clip_id, text in csv.reader(f, skipinitialspace=True):
            code, number, _ = clip_id.split("_")
            clips.append(
                Clip(
                    clip_id=clip_id,
                    speaker_id=f"{code}_{number}",
                    region=REGIONS[code[:2]],
                    text=text.strip(),
                    path=folder / f"{clip_id}.wav",
                    details=labels.get(text.strip(), ()),
                )
            )
    return sorted(clips, key=lambda c: c.clip_id)
