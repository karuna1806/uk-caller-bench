"""Build the public page. Every number on it is read from a file in runs/, never typed in.

The page is plain files: one HTML page, one stylesheet, one script, some sound. It needs no
server and no framework, so it costs nothing to host and will still open in ten years.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import zlib
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from scipy.signal import spectrogram

from ..agent.cards import DAYS, load_cards, number_words
from ..agent.desk import VERSIONS
from ..data import ROOT, load_clips, load_labels
from ..people import QUESTIONS
from ..phone import CONDITIONS, MODEL_RATE
from ..runs import RUNS, read_json, read_lines, write_json
from ..score import MONTHS, RIGHT, SAME, WRONG, load_same_sound, words
from .calls import agent_section
from .picture import COLOURS, callers

HERE = Path(__file__).parent
OUT = ROOT / "site"
CODES = {RIGHT: 0, SAME: 1, WRONG: 2}
TESTS = 8  # recordings in the listening test
EXAMPLE = "Alisha"  # the one shown as two sound pictures
SPOKEN = (2.50, 2.88)  # when that name is said, in seconds, found from the "sh" in the picture
MARGIN = 0.25  # seconds of quiet kept at each end of a clip

SHORT = {
    "whisper-large-v3-turbo": "Whisper",
    "apple-speech-en-gb": "Apple Speech",
    "gemma4-12b-audio": "Gemma 4",
}


def comparable_runs() -> list[dict]:
    """The biggest set of finished runs that used the same recordings."""
    groups = defaultdict(list)
    for folder in sorted(RUNS.iterdir()):
        if not (folder / "summary.json").exists():
            continue
        config = read_json(folder / "config.json")
        seen = folder / "seen_before.json"
        groups[(tuple(config["archives"]), config["clips"])].append(
            {
                "folder": folder,
                "config": config,
                "name": SHORT.get(config["model"], config["model"]),
                "summary": read_json(folder / "summary.json"),
                "seen": read_json(seen) if seen.exists() else None,
            }
        )
    return max(groups.items(), key=lambda g: (g[0][1], len(g[1])))[1]


def every_detail(runs: list[dict]) -> list[dict]:
    """One entry per detail, with what every model wrote for it on every line."""
    said, found = {}, {}
    for i, run in enumerate(runs):
        heard = {}
        for p in read_lines(run["folder"] / "predictions.jsonl"):
            said[p["clip_id"]] = p["said"]
            heard[(p["clip_id"], p["condition"])] = p["heard"]
        for m in read_lines(run["folder"] / "details.jsonl"):
            key = (m["clip_id"], m["type"], m["expected"])
            d = found.setdefault(
                key,
                {
                    "clip": m["clip_id"],
                    "said": said[m["clip_id"]],
                    "type": m["type"],
                    "want": m["expected"],
                    "heard": [{} for _ in runs],
                },
            )
            wrote = as_written(heard[(m["clip_id"], m["condition"])], m["heard_as"])
            d["heard"][i][m["condition"]] = [CODES[m["mark"]], wrote]
    return list(found.values())


def as_written(answer: str, part: str) -> str:
    """Marking ignores capitals and commas. The page shows the words as the model wrote them."""
    shown = answer.split()
    keys = ["".join(words(w)) for w in shown]
    want = "".join(words(part))
    for start in range(len(shown)):
        for end in range(start + 1, len(shown) + 1):
            if want and "".join(keys[start:end]) == want:
                return " ".join(shown[start:end]).strip('.,;:!?"“”')
    return part


def pick_tests(details: list[dict]) -> list[dict]:
    """Recordings that fooled at least one model on the phone line, easiest first, one per clip."""
    fooled = [
        (sum(h["phone"][0] == CODES[WRONG] for h in d["heard"]), len(d["want"]), d)
        for d in details
        if d["type"] != "date"
    ]
    tests, clips = [], set()
    for wrong, _, d in sorted(fooled, key=lambda f: f[:2]):
        if wrong and d["clip"] not in clips:
            clips.add(d["clip"])
            before, after = d["said"].split(d["want"], 1)
            tests.append(d | {"before": before, "after": after})
    return tests[:TESTS]


def edges(sound: np.ndarray) -> tuple[int, int]:
    """Where the talking starts and ends, so nobody has to wait through a silent second."""
    step = MODEL_RATE // 50
    level = np.sqrt((sound[: len(sound) // step * step].reshape(-1, step) ** 2).mean(axis=1))
    loud = np.flatnonzero(level > 0.01)
    margin = int(MARGIN * MODEL_RATE)
    return max(0, loud[0] * step - margin), min(len(sound), (loud[-1] + 1) * step + margin)


def copies(clip) -> tuple[dict[str, np.ndarray], tuple[float, float]]:
    """Both copies, cut at the same two moments, and those moments in seconds."""
    audio, rate = sf.read(clip.path, dtype="float64")
    sounds = {name: make(audio, rate) for name, make in CONDITIONS.items()}
    start, end = edges(sounds["clean"])
    return {n: x[start:end] for n, x in sounds.items()}, (start / MODEL_RATE, end / MODEL_RATE)


def save_sound(path: Path, sound: np.ndarray) -> None:
    """Both copies are turned up by the same amount, so the only difference is still the line."""
    louder = min(2.0, 0.97 / np.abs(sound).max())
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, sound * louder, MODEL_RATE, format="MP3", bitrate_mode="VARIABLE",
             compression_level=0.6)  # fmt: skip


def save_picture(path: Path, sound: np.ndarray, width: int = 900, height: int = 240) -> None:
    """A sound picture: time runs left to right, low sounds at the bottom, dark means loud."""
    n = 512
    _, _, power = spectrogram(sound, MODEL_RATE, nperseg=n, noverlap=n - len(sound) // width - 1)
    level = 10 * np.log10(power + 1e-12)
    top = np.percentile(level, 99.7)
    shade = np.clip((level - (top - 62)) / 62, 0, 1) ** 1.4
    rows = np.linspace(shade.shape[0] - 1, 0, height)
    columns = np.linspace(0, shade.shape[1] - 1, width).round().astype(int)
    low = np.floor(rows).astype(int)
    high = np.minimum(low + 1, shade.shape[0] - 1)
    part = (rows - low)[:, None]
    picture = shade[low][:, columns] * (1 - part) + shade[high][:, columns] * part
    # Black with a varying see-through amount, in 16 steps, so one file suits any background.
    save_png(path, (np.round(picture * 15)).astype(np.uint8))


def save_png(path: Path, steps: np.ndarray) -> None:
    """A tiny PNG writer for 16 steps of see-through black. Saves needing an image library."""
    height, width = steps.shape
    pairs = (steps[:, ::2] << 4) | np.pad(steps[:, 1::2], ((0, 0), (0, width % 2)))
    rows = b"".join(b"\0" + row.tobytes() for row in pairs)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    header = struct.pack(">IIBBBBB", width, height, 4, 3, 0, 0, 0)
    alpha = bytes(round(i * 255 / 15) for i in range(16))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"PLTE", b"\0\0\0" * 16)
        + chunk(b"tRNS", alpha)
        + chunk(b"IDAT", zlib.compress(rows, 9))
        + chunk(b"IEND", b"")
    )


def findings(runs: list[dict], details: list[dict]) -> dict[str, str]:
    """The sentences above the table. Every number and example in them comes from the runs."""
    clean = [r["summary"]["details"]["clean"]["all"] for r in runs]
    both = [(a, b) for a in range(len(runs)) for b in range(len(runs))]
    # Best of all: two models with the same score that went wrong in opposite ways.
    level = [(a, b) for a, b in both if clean[a][RIGHT] == clean[b][RIGHT]]
    a, b = max(level, key=lambda ab: clean[ab[1]][WRONG] - clean[ab[0]][WRONG])
    same_score = clean[b][WRONG] > clean[a][WRONG]
    if not same_score:
        a, b = max(both, key=lambda ab: clean[ab[1]][WRONG] - clean[ab[0]][WRONG])
    speller, swapper, total = runs[a]["name"], runs[b]["name"], clean[a]["total"]
    opening = (
        f"{speller} and {swapper} both got {clean[a][RIGHT]} of {total} details right on clean audio."
        if same_score
        else f"{speller} got {clean[a][RIGHT]} of {total} details right on clean audio, and "
        f"{swapper} {clean[b][RIGHT]}."
    )
    return {
        "headline": "The same score can hide a very different risk"
        if same_score
        else "Models go wrong in different ways",
        "story": f"{opening} Of the rest, {speller} got the sound right {clean[a][SAME]} times and only "
        f"the spelling wrong, such as {examples(details, a, SAME, 1)}. A good search can still find "
        f"those. {swapper} wrote something else {clean[b][WRONG]} times, such as "
        f"{examples(details, b, WRONG, 2)}. Those look like good answers, so nobody would check them.",
        "word_line": f"{speller} got only {runs[a]['summary']['word_error_rate']['clean']:.1%} of all "
        f"words wrong on clean audio. But it missed {1 - clean[a][RIGHT] / total:.0%} of the names, "
        "places and dates, and those are the words a booking depends on.",
    }


def examples(details: list[dict], model: int, mark: str, how_many: int) -> str:
    """The shortest mistakes that turned one real name or place into another, as "Perth for Bath"."""
    real = {"".join(words(d.value)) for found in load_labels().values() for d in found}
    made = []
    for d in details:
        code, wrote = d["heard"][model]["clean"]
        if code == CODES[mark] and wrote:
            known = "".join(words(wrote)) in real
            made.append((mark == WRONG and not known, len(d["want"]), f"{wrote} for {d['want']}"))
    return " and ".join(text for *_, text in sorted(made)[:how_many])


def seen_line(runs: list[dict]) -> str:
    """Did a model leave out punctuation only on this dataset's own recordings?"""
    lines = []
    for run in (r for r in runs if r["seen"]):
        real, fake = (run["seen"][k]["clean"] for k in ("real_recordings", "computer_voices"))
        share = [x["end_with_punctuation"] / x["answers"] for x in (real, fake)]
        verdict = "has probably met it" if share[0] < 0.5 < share[1] else "shows no sign of it"
        lines.append(f"{run['name']} {verdict}")
    return "; ".join(lines) + "."


PLACES = ("Scotland", "Northern Ireland", "Northern England", "The Midlands", "Wales",
          "Southern England", "Ireland", "Somewhere else")  # fmt: skip
WORDING = (
    "I agree that my recordings can be used to test voice AI, and that some of them will be "
    "published for anyone to use, under the CC BY-SA 4.0 licence."
)


def template(name: str):
    return Environment(
        loader=FileSystemLoader(HERE), autoescape=True, undefined=StrictUndefined,
        trim_blocks=True, lstrip_blocks=True,
    ).get_template(name)  # fmt: skip


def as_data(value) -> str:
    """JSON that is safe to put inside a page."""
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def recording_page(out: Path) -> None:
    """The page where volunteers record. It runs on their device and sends nothing anywhere."""

    def day(d) -> str:
        return f"{d.day} {MONTHS[d.month - 1].title()}"

    cards = [
        {
            "card": c.number,
            "name": c.person.name,
            "born": f"{day(c.person.date_of_birth)} {c.person.date_of_birth.year}",
            "postcode": c.person.postcode,
            "slot": f"{DAYS[c.slot.weekday()]} {day(c.slot)}, {c.slot:%H:%M}",
        }
        for c in load_cards()
    ]
    questions = [{"key": k, "asks": asks, "help": tip} for k, (asks, tip) in QUESTIONS.items()]
    data = {"cards": cards, "questions": questions, "wording": WORDING}
    (out / "record").mkdir(exist_ok=True)
    html = template("record.html").render(places=PLACES, wording=WORDING, data=as_data(data))
    (out / "record" / "index.html").write_text(html, encoding="utf-8")
    shutil.copyfile(HERE / "record.js", out / "record" / "record.js")


def build(url: str = "", out: Path = OUT) -> Path:
    """`url` is where the page will live. Links shared elsewhere need it to show their picture."""
    runs = comparable_runs()
    details = every_detail(runs)
    tests = pick_tests(details)
    out.mkdir(exist_ok=True)

    needed = {d["clip"] for d in details}
    clips = {}
    for archive in runs[0]["config"]["archives"]:
        try:
            clips |= {c.clip_id: c for c in load_clips(archive) if c.clip_id in needed}
        except FileNotFoundError:
            print(f"{archive} is not downloaded, so its sound files are left as they are")
    example = next((d for d in details if d["want"] == EXAMPLE), details[0])
    pictures = {(t["clip"], "phone") for t in tests} | {(example["clip"], c) for c in CONDITIONS}
    for clip_id, clip in clips.items():
        files = {c: out / "audio" / f"{clip_id}-{c}.mp3" for c in CONDITIONS}
        drawings = {c: out / "sound" / f"{clip_id}-{c}.png" for c in CONDITIONS}
        wanted = [c for c in CONDITIONS if (clip_id, c) in pictures and not drawings[c].exists()]
        if wanted or not all(f.exists() for f in files.values()):
            for condition, sound in copies(clip)[0].items():
                save_sound(files[condition], sound)
                if condition in wanted:
                    save_picture(drawings[condition], sound)

    if example["clip"] in clips:
        _, (start, end) = copies(clips[example["clip"]])
        band = tuple((t - start) / (end - start) for t in SPOKEN)
        write_json(out / "sound" / "band.json", band)
    speakers = runs[0]["summary"]["details"]["clean"]["all"]["speakers"]
    data = {
        "models": [r["name"] for r in runs],
        "details": details,
        "tests": tests,
        "sameSound": sorted(sorted(g) for g in load_same_sound()),
    }
    agent = agent_section()
    calls = (
        json.dumps(agent["data"], ensure_ascii=False, separators=(",", ":")) if agent else "null"
    )
    (out / "calls.js").write_text(f"window.CALLS = {calls};\n", encoding="utf-8")
    for theme in COLOURS if agent else ():
        (out / f"callers-{theme}.svg").write_text(callers(agent, theme), encoding="utf-8")
    html = template("page.html").render(
        url=url and url.rstrip("/") + "/",
        runs=runs,
        how_many=number_words(len(runs)).capitalize(),
        details=details,
        tests=tests,
        example=example,
        band=read_json(out / "sound" / "band.json"),
        speakers=speakers,
        speakers_word=number_words(speakers).capitalize() if speakers < 10 else speakers,
        calls_made=len(load_cards()) * len(VERSIONS),
        clips=runs[0]["config"]["clips"],
        agent=agent,
        findings=findings(runs, details),
        seen_line=seen_line(runs),
        data=as_data(data),
    )
    (out / "index.html").write_text(re.sub(r"\n\s*\n+", "\n", html), encoding="utf-8")
    for name in ("style.css", "app.js", "card.png", "hanken-grotesk.woff2", "OFL.txt"):
        shutil.copyfile(HERE / name, out / name)
    recording_page(out)
    return out
