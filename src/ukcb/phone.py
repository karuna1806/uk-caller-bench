"""Turn a studio recording into what arrives at the other end of a phone call."""

from __future__ import annotations

from math import gcd

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

MODEL_RATE = 16_000  # speech models expect 16,000 samples a second
PHONE_RATE = 8_000  # a standard phone codec carries 8,000
LEVEL_DBFS = -26.0  # usual speech level for phone testing


def _resample(x: np.ndarray, rate_in: int, rate_out: int) -> np.ndarray:
    k = gcd(rate_in, rate_out)
    return resample_poly(x, rate_out // k, rate_in // k)


def set_level(x: np.ndarray, rate: int, dbfs: float = LEVEL_DBFS) -> np.ndarray:
    """Bring the talking (not the silence around it) to one standard loudness."""
    size = rate // 50  # 20 ms frames
    frames = x[: len(x) // size * size].reshape(-1, size)
    power = (frames**2).mean(axis=1)
    talking = power[power > power.max() * 10**-3.5]  # within 35 dB of the loudest frame
    gain = 10 ** (dbfs / 20) / np.sqrt(talking.mean())
    return np.clip(x * gain, -1.0, 1.0)


def clean(x: np.ndarray, rate: int) -> np.ndarray:
    """The comparison copy: same loudness, no phone line."""
    return _resample(set_level(x, rate), rate, MODEL_RATE).astype(np.float32)


def phone(x: np.ndarray, rate: int) -> np.ndarray:
    """The phone copy: 8 kHz, 300 to 3,400 Hz, squeezed to 8 bits with A-law and back."""
    x = _resample(set_level(x, rate), rate, PHONE_RATE)
    x = sosfilt(butter(4, [300, 3400], btype="bandpass", fs=PHONE_RATE, output="sos"), x)
    pcm = np.round(np.clip(x, -1.0, 1.0) * 32767).astype(np.int16)
    x = alaw_decode(alaw_encode(pcm)) / 32768
    return _resample(x, PHONE_RATE, MODEL_RATE).astype(np.float32)


CONDITIONS = {"clean": clean, "phone": phone}


# --- A-law, the UK and European version of the G.711 phone codec ---------------------------
# It stores each sample in 8 bits: 1 for the sign, 3 for how loud, 4 for the fine position.
# Quiet sounds get small steps and loud sounds get big ones, which is how ears work too.


def alaw_encode(pcm: np.ndarray) -> np.ndarray:
    x = pcm.astype(np.int32) >> 3
    positive = x >= 0
    size = np.where(positive, x, -x - 1)
    loud = np.maximum(np.frexp(size.astype(np.float64))[1] - 5, 0)  # which of 8 loudness steps
    fine = (size >> np.maximum(loud, 1)) & 0x0F
    return (((loud << 4) | fine) ^ np.where(positive, 0xD5, 0x55)).astype(np.uint8)


def alaw_decode(codes: np.ndarray) -> np.ndarray:
    a = codes.astype(np.int32) ^ 0x55
    loud = (a >> 4) & 0x07
    size = ((a & 0x0F) << 4) + np.where(loud == 0, 8, 0x108)
    size = size << np.maximum(loud - 1, 0)
    return np.where(a & 0x80, size, -size).astype(np.int16)
