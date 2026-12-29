"""The parts of a live call that can be checked without a room: timing and the recording."""

import numpy as np
import pytest

from ukcb.agent.calls import summarise
from ukcb.agent.live import MODEL_RATE, reply_gaps


def talk(*spans, seconds=10):
    """One channel with sound in the given spans of time, and near silence everywhere else."""
    out = np.random.default_rng(1).normal(0, 0.0005, seconds * MODEL_RATE)
    for start, end in spans:
        t = np.arange(int((end - start) * MODEL_RATE)) / MODEL_RATE
        out[int(start * MODEL_RATE) :][: len(t)] += 0.3 * np.sin(2 * np.pi * 300 * t)
    return out


def test_the_gap_runs_from_the_callers_last_sound_to_the_agents_first():
    caller = [(1.0, 2.0), (5.0, 6.5)]
    call = np.stack([talk(*caller), talk((2.8, 4.0), (8.0, 9.0))], axis=1)
    assert reply_gaps(call, caller) == pytest.approx([0.8, 1.5], abs=0.02)


def test_talking_over_the_caller_is_not_a_fast_reply():
    caller = [(1.0, 3.0)]
    call = np.stack([talk(*caller), talk((2.4, 5.0))], axis=1)
    assert reply_gaps(call, caller) == pytest.approx([-0.6], abs=0.02)


def test_an_agent_that_never_answers_has_no_gap():
    call = np.stack([talk((1.0, 2.0)), talk()], axis=1)
    assert reply_gaps(call, [(1.0, 2.0)]) == []


def test_talking_over_is_counted_apart_from_the_delay():
    row = {"kind": "date", "outcome": "right_booking", "card": 1, "claimed_early": [], "turns": 3}
    s = summarise([row | {"reply_gaps": [1.0, 2.0, 3.0, -0.4]}])
    assert (s["reply_gap_middle"], s["talked_over_the_caller"], s["replies"]) == (2.0, 1, 4)
