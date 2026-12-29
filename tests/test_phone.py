import numpy as np
import pytest

from ukcb.phone import MODEL_RATE, alaw_decode, alaw_encode, clean, phone, set_level

RATE = 48_000


def tone(hz: float, seconds: float = 1.0) -> np.ndarray:
    return 0.1 * np.sin(2 * np.pi * hz * np.arange(int(RATE * seconds)) / RATE)


def loudness(x: np.ndarray) -> float:
    middle = x[len(x) // 4 : -len(x) // 4]  # skip the filter starting up
    return 20 * np.log10(np.sqrt((middle**2).mean()) + 1e-12)


def test_alaw_matches_a_second_codec_for_every_possible_sample():
    audioop = pytest.importorskip("audioop")  # Python's own G.711, removed in 3.13
    every = np.arange(-32768, 32768, dtype=np.int16)
    codes = alaw_encode(every)
    assert codes.tobytes() == audioop.lin2alaw(every.tobytes(), 2)
    every_code = np.arange(256, dtype=np.uint8)
    assert alaw_decode(every_code).tobytes() == audioop.alaw2lin(every_code.tobytes(), 2)


def test_phone_line_keeps_voice_range_and_removes_the_rest():
    assert loudness(phone(tone(1000), RATE)) == pytest.approx(-26, abs=1)  # survives
    assert loudness(phone(tone(100), RATE)) < -50  # too low for a phone line
    # 6 kHz is far above what 8,000 samples a second can hold. It must not fold back either.
    assert loudness(phone(tone(6000), RATE)) < -50


def test_clean_copy_keeps_the_high_sounds_the_phone_loses():
    assert loudness(clean(tone(6000), RATE)) == pytest.approx(-26, abs=1)


def test_both_copies_are_the_same_length():
    x = tone(500, 2.0)
    assert len(clean(x, RATE)) == len(phone(x, RATE)) == 2 * MODEL_RATE


def test_level_ignores_silence_around_the_talking():
    talking = tone(500)
    padded = np.concatenate([np.zeros(RATE * 3), talking, np.zeros(RATE * 3)])
    a, b = set_level(talking, RATE), set_level(padded, RATE)
    assert np.abs(a).max() == pytest.approx(np.abs(b).max(), rel=0.02)
