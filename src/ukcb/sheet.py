"""An answer sheet, for speech models that do not run here.

Hand out the recordings, let any program in any language write down what it hears, and mark the
answers by the same rules as everybody else's. Nobody has to read this code, or hand over a model.
"""

from __future__ import annotations

import csv
from pathlib import Path

import soundfile as sf

from .data import load_clips
from .fetch import ARCHIVES
from .measure import score
from .phone import CONDITIONS, MODEL_RATE
from .runs import RUNS, write_json, write_lines

COLUMNS = ["file", "heard"]


def file_name(archive: str, condition: str, clip_id: str) -> str:
    return f"{archive}/{condition}/{clip_id}.wav"


def export(archives: list[str], folder: Path) -> None:
    """Every recording, clean and over the phone line, and a sheet with one line for each."""
    sheet = folder / "answers.csv"
    if sheet.exists():
        raise SystemExit(
            f"{sheet} is already there and may have answers in it. Use another folder."
        )
    names = []
    for archive in archives:
        clips = load_clips(archive)
        for condition, make in CONDITIONS.items():
            (folder / archive / condition).mkdir(parents=True, exist_ok=True)
            for clip in clips:
                name = file_name(archive, condition, clip.clip_id)
                sf.write(folder / name, make(*sf.read(clip.path, dtype="float64")), MODEL_RATE)
                names.append(name)
    with sheet.open("w", encoding="utf-8", newline="") as f:
        rows = csv.writer(f, lineterminator="\n")
        rows.writerow(COLUMNS)
        rows.writerows([name, ""] for name in names)
    print(f"{len(names)} recordings. Write what your model hears in the second column of {sheet}")


def read_sheet(path: Path) -> dict[str, str]:
    """What was heard in each file. Spreadsheets add an invisible mark at the start: that is fine."""
    heard: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        if rows.fieldnames != COLUMNS:
            raise SystemExit(f"The first line of the sheet must be: {','.join(COLUMNS)}")
        for row in rows:
            if None in row:
                raise SystemExit(f"Line {rows.line_num} has a comma that is not inside quotes.")
            if row["file"] in heard:
                raise SystemExit(f"This recording is in the sheet twice: {row['file']}")
            heard[row["file"]] = (row["heard"] or "").strip()
    return heard


def mark(sheet: Path, run: str, model: str) -> None:
    """Turn a full sheet into a run folder like any other, and mark it."""
    folder = RUNS / run
    if folder.exists():
        raise SystemExit(f"There is already a run called {run}. Use another name.")
    heard = read_sheet(sheet)
    archives = sorted({name.split("/")[0] for name in heard} & set(ARCHIVES))
    clips = {archive: load_clips(archive) for archive in archives}
    answers, missing = [], []
    for condition in CONDITIONS:
        for archive in archives:
            for clip in clips[archive]:
                name = file_name(archive, condition, clip.clip_id)
                if name not in heard:
                    missing.append(name)
                    continue
                answers.append(
                    {
                        "clip_id": clip.clip_id,
                        "speaker_id": clip.speaker_id,
                        "region": clip.region,
                        "condition": condition,
                        "said": clip.text,
                        "heard": heard.pop(name),
                    }
                )
    if heard:
        raise SystemExit(f"There is no such recording: {next(iter(heard))}")
    if missing:
        raise SystemExit(
            f"{len(missing)} recordings have no line, for example {missing[0]}. If the model heard "
            "nothing, keep the line and leave the answer empty."
        )
    folder.mkdir(parents=True)
    write_json(
        folder / "config.json",
        {
            "archives": archives,
            "clips": sum(map(len, clips.values())),
            "model": model,
            "model_version": None,
            "device": "somewhere else",
            "conditions": list(CONDITIONS),
        },
    )
    write_lines(folder / "predictions.jsonl", answers)
    if empty := sum(not a["heard"] for a in answers):
        print(f"{empty} answers are empty.\n")
    score(run)
