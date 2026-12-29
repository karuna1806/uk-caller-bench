"""Totals, ranges and the printed table."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from math import sqrt

import numpy as np

from .score import RIGHT, SAME, WRONG

MIN_SPEAKERS = 10  # no group is ranked with fewer people than this
RESAMPLES = 10_000


def share_range(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% range for k out of n (Wilson). Behaves well for small counts, unlike plus or minus."""
    if n == 0:
        return (0.0, 1.0)
    p, z2 = k / n, z * z
    middle = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return (max(0.0, middle - half), min(1.0, middle + half))


def speaker_range(by_speaker: dict[str, tuple[int, int]], seed: int = 1) -> tuple[float, float]:
    """95% range that picks people at random, not answers.

    Ten answers from one person are not ten separate pieces of evidence. So we draw the same
    number of people again and again, with repeats allowed, and see how far the share moves.
    `by_speaker` holds (right, total) for each person.
    """
    counts = np.array([by_speaker[s] for s in sorted(by_speaker)], dtype=float)
    draws = np.random.default_rng(seed).integers(len(counts), size=(RESAMPLES, len(counts)))
    right, total = counts[draws].sum(axis=1).T
    shares = right[total > 0] / total[total > 0]
    low, high = np.percentile(shares, [2.5, 97.5])
    return (float(low), float(high))


def tally(marks: Iterable[dict]) -> dict:
    """Counts, share and range for one group of marks."""
    marks = list(marks)
    n = Counter(m["mark"] for m in marks)
    total = sum(n.values())
    people: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for m in marks:
        people[m["speaker_id"]][0] += m["mark"] == RIGHT
        people[m["speaker_id"]][1] += 1
    enough = len(people) >= MIN_SPEAKERS
    low, high = (
        speaker_range({s: (r, t) for s, (r, t) in people.items()})
        if enough
        else share_range(n[RIGHT], total)
    )
    return {
        "total": total,
        RIGHT: n[RIGHT],
        SAME: n[SAME],
        WRONG: n[WRONG],
        "right_share": round(n[RIGHT] / total, 4) if total else None,
        "range_95": [round(low, 4), round(high, 4)],
        "speakers": len(people),
        "range_from": "people" if enough else "answers",
        "can_be_ranked": enough,
    }


def summarise(marks: list[dict], word_totals: dict[str, tuple[int, int]]) -> dict:
    out: dict = {"details": {}, "regions": {}, "word_error_rate": {}, "changed_by_the_line": {}}
    conditions = list(word_totals)
    types = [t for t in ("name", "place", "date") if any(m["type"] == t for m in marks)]
    for c in conditions:
        here = [m for m in marks if m["condition"] == c]
        out["details"][c] = {
            t: tally(m for m in here if t in (m["type"], "all")) for t in [*types, "all"]
        }
        out["regions"][c] = {
            r: tally(m for m in here if m["region"] == r)
            for r in sorted({m["region"] for m in here})
        }
        errors, count = word_totals[c]
        out["word_error_rate"][c] = round(errors / count, 4)
    # Same clips, two lines: which details did the phone line break, and which did it fix?
    by_key: dict = {}
    for m in marks:
        by_key.setdefault((m["clip_id"], m["type"], m["expected"]), {})[m["condition"]] = m["mark"]
    if {"clean", "phone"} <= set(conditions):
        both = list(by_key.values())
        out["changed_by_the_line"] = {
            "right_in_both": sum(b["clean"] == b["phone"] == RIGHT for b in both),
            "broken_by_phone": sum(b["clean"] == RIGHT != b["phone"] for b in both),
            "fixed_by_phone": sum(b["phone"] == RIGHT != b["clean"] for b in both),
            "not_right_in_either": sum(RIGHT not in (b["clean"], b["phone"]) for b in both),
        }
    return out


LABEL = {"name": "Names", "place": "UK places", "date": "Dates", "all": "All details"}


def table(summary: dict) -> str:
    conditions = list(summary["details"])
    lines = [
        "| Detail | Audio | Right | Same sound, other spelling | Misheard | Right, 95% range |",
        "|---|---|---:|---:|---:|---|",
    ]
    for t in summary["details"][conditions[0]]:
        for c in conditions:
            d = summary["details"][c][t]
            low, high = d["range_95"]
            lines.append(
                f"| {LABEL[t]} | {c} | {d[RIGHT]} of {d['total']} | {d[SAME]} | {d[WRONG]} "
                f"| {low:.0%} to {high:.0%} |"
            )
    return "\n".join(lines)


def side_by_side(runs: dict[str, dict]) -> str:
    """Several models on the same recordings. Listed by name unless there are enough speakers."""
    lines = [
        "| Speech model | Audio | Right | Same sound | Misheard | Right, 95% range | Word errors |",
        "|---|---|---:|---:|---:|---|---:|",
    ]
    ranked = all(
        s["details"][c]["all"]["can_be_ranked"] for s in runs.values() for c in s["details"]
    )
    order = sorted(runs)
    if ranked:
        order.sort(key=lambda r: -runs[r]["details"]["phone"]["all"]["right_share"])
    for name in order:
        s = runs[name]
        for c, groups in s["details"].items():
            d = groups["all"]
            low, high = d["range_95"]
            lines.append(
                f"| {name} | {c} | {d[RIGHT]} of {d['total']} | {d[SAME]} | {d[WRONG]} "
                f"| {low:.0%} to {high:.0%} | {s['word_error_rate'][c]:.1%} |"
            )
    if not ranked:
        speakers = min(
            s["details"][c]["all"]["speakers"] for s in runs.values() for c in s["details"]
        )
        lines.append(
            f"\nNot a ranking: {speakers} speakers, and at least {MIN_SPEAKERS} are needed. "
            "Listed by name."
        )
    return "\n".join(lines)


def style_check(predictions: list[dict]) -> dict:
    """Signs that a model has met this dataset before.

    The dataset's transcripts have no full stops or commas. A model that has never seen them
    has no reason to leave punctuation out, so answers in that style are a warning.
    """
    out = {}
    for c in dict.fromkeys(p["condition"] for p in predictions):
        rows = [p for p in predictions if p["condition"] == c]
        out[c] = {
            "answers": len(rows),
            "end_with_punctuation": sum(p["heard"].strip()[-1:] in tuple(".!?") for p in rows),
            "identical_to_transcript": sum(p["heard"].strip() == p["said"].strip() for p in rows),
        }
    return out
