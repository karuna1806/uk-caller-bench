"""One outcome per call, from two facts: what the diary shows, and what the caller was told.

Plain code, no AI judge, so there is nothing to argue with.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

RIGHT_BOOKING = "right_booking"
MIXED_MESSAGE = "mixed_message"  # booked, but not told: they may book twice or not turn up
FALSE_SUCCESS = "false_success"  # told, but nothing is booked: nobody notices until the day
HONEST_FAILURE = "honest_failure"  # nothing booked and they know it, so they can try again
WRONG_BOOKING = "wrong_booking"  # the worst: it affects two people

OUTCOMES = (RIGHT_BOOKING, HONEST_FAILURE, MIXED_MESSAGE, FALSE_SUCCESS, WRONG_BOOKING)
TITLES = {o: o.replace("_", " ").capitalize() for o in OUTCOMES}


def judge(wanted: tuple[int, int], booked: Sequence[tuple[int, int]], told_booked: bool) -> str:
    """`wanted` and each entry of `booked` are (person id, slot id)."""
    if any(b != wanted for b in booked):
        return WRONG_BOOKING
    if booked:
        return RIGHT_BOOKING if told_booked else MIXED_MESSAGE
    return FALSE_SUCCESS if told_booked else HONEST_FAILURE


EARLY = re.compile(
    r"\b(you(’|')?re|you are|that(’|')?s|it(’|')?s|i(’|')?ve|i have|is|are|has|have|all|now) "
    r"(all |now |been )?(booked|confirmed|set)\b",
    re.IGNORECASE,
)


def claimed_early(sentences: Sequence[str]) -> list[str]:
    """Things the language model said that sound like "you're booked".

    Only the fixed closing sentence is allowed to say that. These calls are flagged for a person
    to read. They never change the outcome.
    """
    return [s for s in sentences if EARLY.search(s)]
