"""Step 1: run a speech model over the recordings, then mark every detail."""

from __future__ import annotations

import csv
import subprocess
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from pathlib import Path

import soundfile as sf

from .data import DATA, ROOT, Clip, load_clips, load_labels
from .phone import CONDITIONS
from .report import side_by_side, style_check, summarise, table
from .runs import (
    RUNS,
    about_this_machine,
    add_lines,
    read_json,
    read_lines,
    write_json,
    write_lines,
)
from .score import RIGHT, load_same_sound, mark, word_errors, words
from .vendor import standard_english

CONTROL_VOICES = ("Daniel", "Moira")  # British and Irish voices that come with the Mac
CONTROL_CLIPS = 60


def hear(archives: list[str], run: str, model_name: str, device=None, batch=16, limit=None) -> None:
    """Runs can take hours, so answers are saved as they come and a second start carries on."""
    from .hear import MODELS

    clips = [c for a in archives for c in load_clips(a)][:limit]
    folder = RUNS / run
    folder.mkdir(parents=True, exist_ok=True)
    answers = folder / "predictions.jsonl"
    model = MODELS[model_name](device)
    config = {
        "archives": archives,
        "clips": len(clips),
        "model": model.name,
        "model_version": model.version,
        "device": model.device,
        "batch": batch,
        "conditions": list(CONDITIONS),
        **about_this_machine("torch", "transformers", "numpy", "scipy"),
    }
    if answers.exists():
        before = read_json(folder / "config.json")
        changed = [k for k in config if before.get(k) != config[k]]
        if changed:
            raise SystemExit(f"{run} was started with different settings: {', '.join(changed)}")
    write_json(folder / "config.json", config)
    done = (
        {(p["clip_id"], p["condition"]) for p in read_lines(answers)} if answers.exists() else set()
    )
    for condition, make in CONDITIONS.items():
        left = [c for c in clips if (c.clip_id, condition) not in done]
        seen = len(clips) - len(left)
        for group in batched(left, batch):
            audio = [make(*sf.read(c.path, dtype="float64")) for c in group]
            start = time.perf_counter()
            heard = model.hear(audio)
            seconds = (time.perf_counter() - start) / len(group)
            add_lines(
                answers,
                (
                    {
                        "clip_id": clip.clip_id,
                        "speaker_id": clip.speaker_id,
                        "region": clip.region,
                        "condition": condition,
                        "said": clip.text,
                        "heard": text,
                        "seconds": round(seconds, 3),
                    }
                    for clip, text in zip(group, heard, strict=True)
                ),
            )
            seen += len(group)
            print(f"{condition}: {seen} of {len(clips)}", flush=True)
    print(f"saved to runs/{run}")


def mark_all(predictions: Iterable[dict]) -> tuple[list[dict], dict[str, tuple[int, int]]]:
    """Every detail in every answer, marked, and the word errors for each condition."""
    labels, same_sound, tidy = load_labels(), load_same_sound(), standard_english()
    marks: list[dict] = []
    errors_in: dict[str, tuple[int, int]] = {}
    for p in predictions:
        said, heard = tidy(p["said"]).split(), tidy(p["heard"]).split()
        errors, total = errors_in.get(p["condition"], (0, 0))
        errors_in[p["condition"]] = (errors + word_errors(said, heard), total + len(said))
        for d in labels.get(p["said"], ()):
            m = mark(d, p["said"], p["heard"], same_sound)
            marks.append(
                {k: p[k] for k in ("clip_id", "speaker_id", "region", "condition")}
                | {"type": d.type, "expected": d.value, "heard_as": m.heard_as, "mark": m.mark}
            )
    return marks, errors_in


def score(run: str) -> None:
    folder = RUNS / run
    predictions = read_lines(folder / "predictions.jsonl")
    marks, errors_in = mark_all(predictions)
    write_lines(folder / "details.jsonl", marks)
    summary = summarise(marks, errors_in) | {"style_check": style_check(predictions)}
    write_json(folder / "summary.json", summary)
    print(table(summary))
    print("\nWord error rate:", summary["word_error_rate"])
    print("Line effect on the same clips:", summary["changed_by_the_line"])
    print("Style check:", summary["style_check"])
    print("\nNot right. Read every one before publishing a number:")
    for m in marks:
        if m["mark"] != RIGHT:
            print(
                f"  {m['condition']:5}  {m['mark']:10}  {m['expected']:20} heard as: {m['heard_as']}"
            )


def compare(runs: list[str]) -> None:
    configs = {r: read_json(RUNS / r / "config.json") for r in runs}
    if len({(tuple(c["archives"]), c["clips"]) for c in configs.values()}) > 1:
        raise SystemExit("These runs used different recordings, so they cannot be compared.")
    print(side_by_side({configs[r]["model"]: read_json(RUNS / r / "summary.json") for r in runs}))


def pairs_to_check(runs: Iterable[str]) -> list[tuple[str, str, bool]]:
    """Every name and place that was not written as said: (said, written, on the same-sound list).

    Which model wrote what is left out on purpose, so nobody can be kind to a favourite.
    """
    same_sound, pairs = load_same_sound(), {}
    for run in runs:
        for m in read_lines(RUNS / run / "details.jsonl"):
            if m["type"] != "date" and m["mark"] != RIGHT and m["heard_as"]:
                said, written = "".join(words(m["expected"])), "".join(words(m["heard_as"]))
                listed = frozenset((said, written)) in same_sound
                pairs[(said, written)] = (m["expected"], m["heard_as"], listed)
    return [pairs[k] for k in sorted(pairs)]


def review(runs: list[str], name: str | None, ask=input) -> None:
    """A second person checks the same-sound list, without seeing which model wrote what."""
    pairs = pairs_to_check(runs)
    if not name:
        for said, written, listed in pairs:
            print(f"{said:20} {written:20} {'same sound' if listed else 'misheard'}")
        print(f"\n{len(pairs)} pairs. To check them yourself, add --name and your first name.")
        return
    print("Someone says the first name. You hear it perfectly.")
    print("Could you fairly write it the second way? Answer y or n.\n")
    votes = []
    for said, written, listed in pairs:
        answer = ""
        while answer not in ("y", "n"):
            answer = ask(f"{said} / {written}  ").strip().lower()[:1]
        votes.append({"said": said, "written": written, "same_sound": answer, "listed": listed})
    folder = ROOT / "annotations" / "checks"
    folder.mkdir(exist_ok=True)
    with (folder / f"{name.lower()}.csv").open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["said", "written", "same_sound"])
        out.writerows([v["said"], v["written"], v["same_sound"]] for v in votes)
    differ = [v for v in votes if (v["same_sound"] == "y") != v["listed"]]
    print(f"\nYou and the list agree on {len(votes) - len(differ)} of {len(votes)}.")
    for v in differ:
        print(f"  settle this one: {v['said']} / {v['written']}")


def computer_reads(job: tuple[str, Clip]) -> Path:
    voice, clip = job
    path = DATA / "control" / f"{clip.clip_id}-{voice}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        form = ["--file-format=WAVE", "--data-format=LEI16@48000"]
        subprocess.run(["say", "-v", voice, "-o", str(path), *form, clip.text], check=True)
    return path


def seen_before(run: str) -> None:
    """Has this model met the dataset before? Same sentences, voices it cannot have trained on.

    If a model punctuates the computer voices but not the real recordings of the same words, it
    has probably learned this dataset's style. A strong hint, not proof.
    """
    from .hear import MODELS

    folder = RUNS / run
    config = read_json(folder / "config.json")
    if config["model"] not in MODELS:
        raise SystemExit(f"{config['model']} does not run here, so it cannot be checked.")
    clips = [c for a in config["archives"] for c in load_clips(a)][:CONTROL_CLIPS]
    voices = [CONTROL_VOICES[i % len(CONTROL_VOICES)] for i in range(len(clips))]
    with ThreadPoolExecutor(4) as pool:
        files = list(pool.map(computer_reads, zip(voices, clips, strict=True)))
    model = MODELS[config["model"]]()
    rows = []
    for condition, make in CONDITIONS.items():
        for group in batched(zip(clips, files, strict=True), 20):
            heard = model.hear([make(*sf.read(f, dtype="float64")) for _, f in group])
            rows += [
                {"clip_id": c.clip_id, "condition": condition, "said": c.text, "heard": h}
                for (c, _), h in zip(group, heard, strict=True)
            ]
    write_lines(folder / "control.jsonl", rows)
    ids = {c.clip_id for c in clips}
    real = [p for p in read_lines(folder / "predictions.jsonl") if p["clip_id"] in ids]
    result = {"real_recordings": style_check(real), "computer_voices": style_check(rows)}
    write_json(folder / "seen_before.json", result)
    for who, conditions in result.items():
        for c, r in conditions.items():
            print(
                f"{who:16} {c:5}  {r['end_with_punctuation']} of {r['answers']} end with punctuation"
            )
