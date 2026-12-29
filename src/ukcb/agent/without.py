"""What was each rule holding up? Take one away and see what falls.

Adding rules one at a time has a weakness: what a rule seems to be worth depends on its place in
the queue. This does the opposite. It starts from the last version and takes one rule out. Then
every caller rings with every possible mix of mistakes: each of the three details is heard right,
as the twin's, or as nonsense. Last, the calls with one mistake are made again by callers who do
not listen and say yes to whatever is read back.
"""

from __future__ import annotations

import asyncio
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from itertools import product

from ..runs import write_json
from .calls import CALLS, quick_call
from .cards import DETAILS, Card, Person, heard_as, load_cards
from .desk import RULES, Version
from .judge import OUTCOMES
from .stand_in import StandIn
from .voices import NoVoice

RESULTS = CALLS / "one-rule-less.json"
NONSENSE = Person("Quentin", "Zebrowski", date(1961, 2, 17), "ZE3 9QX")  # not in the diary
# The first rule only names the simplest version, so there is nothing to take away.
REMOVED = [None, *list(RULES)[1:]]
# How many details are misheard, and whether the caller listens.
PARTS = {"one": (1, True), "two": (2, True), "three": (3, True), "one, says yes": (1, False)}


def mishearings(card: Card) -> dict[str, Card]:
    """Every way to get one, two or three of this caller's details wrong. If the twin has the same
    name or birthday, hearing the twin's is no mistake, so it is left out."""
    ways = {}
    for whose in product(("right", "twin", "nonsense"), repeat=len(DETAILS)):
        heard, wrong = card, []
        for detail, who in zip(DETAILS, whose, strict=True):
            if who != "right":
                before = heard
                heard = heard_as(heard, card.twin if who == "twin" else NONSENSE, detail)
                wrong.append(f"{detail}: {who}" if heard != before else None)
        if wrong and None not in wrong:
            ways[", ".join(wrong)] = heard
    return ways


def agent_without(rule: str | None) -> Version:
    return Version(f"without-{rule}", "", frozenset(RULES) - {rule})


def make_calls(rule: str | None, part: str, only: str | None = None) -> dict[str, dict]:
    """How the calls end for an agent that has lost this rule, for each mix of mistakes."""
    wrong, listens = PARTS[part]
    deck, agent = load_cards(), agent_without(rule)
    calls = [
        (way, card, heard)
        for card in deck
        for way, heard in mishearings(card).items()
        if way.count(":") == wrong and only in (None, way)
    ]

    async def all_calls() -> list:
        return await asyncio.gather(
            *(
                quick_call(card, agent, NoVoice(), lambda _, h=heard: h, StandIn(), deck, listens)
                for _, card, heard in calls
            )
        )

    ends: dict[str, Counter] = {}
    for (way, _, _), call in zip(calls, asyncio.run(all_calls()), strict=True):
        ends.setdefault(way, Counter()).update(
            {call.result()["outcome"]: 1, "turns": call.desk.turns}
        )
    return {way: {k: n[k] for k in (*OUTCOMES, "turns") if n[k]} for way, n in ends.items()}


def total(results: dict, rule: str, *parts: str) -> Counter:
    ways = (n for part in parts for n in results[rule][part].values())
    return sum((Counter(n) for n in ways), Counter())


def calls_in(count: Counter) -> int:
    return sum(count[o] for o in OUTCOMES)


def report(results: dict) -> str:
    size = {part: calls_in(total(results, "nothing", part)) for part in PARTS}
    lines = [
        "One detail misheard, then two, then all three. Last, one misheard and a caller who says "
        "yes to everything.\n",
        f"| Rule taken away | Right, one ({size['one']}) | Right, two ({size['two']}) "
        f"| Wrong person, any ({size['one'] + size['two'] + size['three']}) "
        f"| Wrong person, says yes ({size['one, says yes']}) | Caller turns, one |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for rule in results:
        one = total(results, rule, "one")
        lines.append(
            f"| {rule} | {one['right_booking']} | {total(results, rule, 'two')['right_booking']} "
            f"| {total(results, rule, 'one', 'two', 'three')['wrong_booking']} "
            f"| {total(results, rule, 'one, says yes')['wrong_booking']} "
            f"| {one['turns'] / calls_in(one):.2f} |"
        )
    return "\n".join(lines)


def run() -> None:
    jobs = [(rule, part) for part in PARTS for rule in REMOVED]
    results: dict[str, dict] = {rule or "nothing": {} for rule in REMOVED}
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        done = pool.map(make_calls, [rule for rule, _ in jobs], [part for _, part in jobs])
        for (rule, part), ends in zip(jobs, done, strict=True):
            results[rule or "nothing"][part] = ends
    write_json(RESULTS, results)
    print(report(results))
