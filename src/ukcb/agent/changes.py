"""Before and after: did a change help, on the very same calls?"""

from __future__ import annotations

from ..runs import read_json, read_lines
from .calls import CALLS, REHEARSALS
from .desk import VERSIONS
from .judge import OUTCOMES, TITLES


def load(run: str) -> list[dict]:
    """Every version in a run, oldest first, with its settings, totals and calls."""
    home = next((h / run for h in (CALLS, REHEARSALS) if (h / run).exists()), None)
    if home is None:
        raise SystemExit(f"There is no run called {run}.")
    return [
        {
            "name": v,
            "config": read_json(home / v / "config.json"),
            "summary": read_json(home / v / "summary.json"),
            "calls": read_lines(home / v / "calls.jsonl"),
            "events": read_lines(home / v / "events.jsonl"),
        }
        for v in VERSIONS
        if (home / v / "summary.json").exists()
    ]


def compare(before: list[dict], after: list[dict]) -> tuple[list[int], list[int]]:
    """The cards whose call ended better, and the ones that ended worse."""

    def place(rows: list[dict]) -> dict:
        return {(r["card"], r["voice"]): OUTCOMES.index(r["outcome"]) for r in rows}

    old, new = place(before), place(after)
    if old.keys() != new.keys():
        raise SystemExit("These versions did not take the same calls, so they cannot be compared.")
    return (
        [card for (card, voice), o in old.items() if new[(card, voice)] < o],
        [card for (card, voice), o in old.items() if new[(card, voice)] > o],
    )


def report(run: str) -> str:
    versions = load(run)
    settings = versions[0]["config"]
    lines = [
        f"{len(settings['cards'])} calls to each version. Ears: {settings['ears']}. "
        f"Brain: {settings['brain']}.\n",
        "| Agent | " + " | ".join(TITLES[o] for o in OUTCOMES) + " | Caller turns |",
        "|---|" + "---:|" * (len(OUTCOMES) + 1),
    ]
    for v in versions:
        counts = " | ".join(str(v["summary"]["outcomes"][o]) for o in OUTCOMES)
        lines.append(f"| {v['name']} | {counts} | {v['summary']['turns_per_call']:.1f} |")
    lines.append("")
    for before, after in zip(versions, versions[1:], strict=False):
        better, worse = compare(before["calls"], after["calls"])
        lines.append(f"{after['name']}: {len(better)} calls ended better, {len(worse)} worse.")
        lines.append(f"  {after['config']['change']}.")
        if worse:
            lines.append(f"  Worse: cards {', '.join(map(str, worse))}")
    return "\n".join(lines)
