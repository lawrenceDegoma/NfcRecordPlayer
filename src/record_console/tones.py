"""Generate original test audio (no copyrighted material): a soft three-note chime.

Used by ``record-console speaker-test`` to verify left/right wiring and by the test
suite as a playable fixture.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path
from typing import Literal

Channel = Literal["left", "right", "both"]

SAMPLE_RATE = 44_100
_NOTES = (523.25, 659.25, 783.99)  # C5, E5, G5 — a gentle major arpeggio
_NOTE_GAP_S = 0.18
_PEAK = 0.25  # about -12 dBFS: polite even at high volume


def chime_samples(duration_s: float = 1.6) -> list[float]:
    total = int(SAMPLE_RATE * duration_s)
    out = [0.0] * total
    for index, freq in enumerate(_NOTES):
        start = int(index * _NOTE_GAP_S * SAMPLE_RATE)
        for n in range(start, total):
            t = (n - start) / SAMPLE_RATE
            attack = min(1.0, t / 0.008)  # 8 ms attack avoids a click
            decay = math.exp(-3.2 * t)
            # Fundamental plus a quiet octave overtone for a bell-like timbre.
            tone = math.sin(2 * math.pi * freq * t) + 0.18 * math.sin(4 * math.pi * freq * t)
            out[n] += attack * decay * tone
    peak = max(abs(s) for s in out) or 1.0
    fade = int(0.05 * SAMPLE_RATE)
    for i in range(fade):  # gentle tail fade to true silence
        out[total - 1 - i] *= i / fade
    return [s / peak * _PEAK for s in out]


def write_chime(path: Path, channel: Channel = "both", duration_s: float = 1.6) -> Path:
    samples = chime_samples(duration_s)
    left_on = channel in ("left", "both")
    right_on = channel in ("right", "both")
    frames = bytearray()
    for s in samples:
        value = int(max(-1.0, min(1.0, s)) * 32767)
        frames += struct.pack("<hh", value if left_on else 0, value if right_on else 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(bytes(frames))
    return path
