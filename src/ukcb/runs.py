"""Run folders. Every answer is kept, so any number can be traced back to one recording."""

from __future__ import annotations

import json
import platform
from collections.abc import Iterable, Iterator
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .data import ROOT

RUNS = ROOT / "runs"


def write_lines(path: Path, rows: Iterable[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")


def add_lines(path: Path, rows: Iterable[dict]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def read_lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", "utf-8")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def about_this_machine(*packages: str) -> dict:
    """What a stranger needs to know to get the same numbers."""

    def installed() -> Iterator[tuple[str, str]]:
        for p in packages:
            try:
                yield p, version(p)
            except PackageNotFoundError:
                continue

    return {
        "machine": f"{platform.system()} {platform.machine()}",
        "python": platform.python_version(),
        "packages": dict(installed()),
    }
