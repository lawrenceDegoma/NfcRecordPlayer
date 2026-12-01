"""LED patterns are bounded, distinct, calm, and rendered with smooth transitions."""

from __future__ import annotations

import time

import pytest

from record_console.config import LedConfig
from record_console.indicators import (
    PLAYING_LEVEL,
    READY_LEVEL,
    FakeLed,
    LedAnimator,
    brightness,
    to_duty,
)
from record_console.state_machine import LedPattern

SAMPLES = range(0, 12_000, 10)


def trace(pattern: LedPattern) -> list[float]:
    return [brightness(pattern, t) for t in SAMPLES]


@pytest.mark.parametrize("pattern", list(LedPattern))
def test_every_pattern_stays_within_0_and_1(pattern):
    assert all(0.0 <= v <= 1.0 for v in trace(pattern))


def test_steady_patterns_are_steady_and_ordered():
    assert set(trace(LedPattern.READY)) == {READY_LEVEL}
    assert set(trace(LedPattern.PLAYING)) == {PLAYING_LEVEL}
    assert PLAYING_LEVEL > READY_LEVEL  # "steady brighter while playing"


def test_patterns_are_pairwise_distinguishable():
    traces = {p: trace(p) for p in LedPattern}
    patterns = list(traces)
    for i, a in enumerate(patterns):
        for b in patterns[i + 1 :]:
            assert traces[a] != traces[b], f"{a} and {b} look identical"


def test_attention_is_three_quick_flashes_per_cycle():
    lit = [brightness(LedPattern.ATTENTION, t) > 0.5 for t in range(0, 3_000)]
    flashes = sum(1 for i, on in enumerate(lit) if on and (i == 0 or not lit[i - 1]))
    assert flashes == 3
    assert sum(lit) == 360  # 3 × 120 ms: quick, then calm for the rest of the cycle


def test_paused_starts_with_two_pulses_then_breathes_gently():
    early = [brightness(LedPattern.PAUSED, t) for t in range(0, 1_100)]
    peaks = sum(1 for a, b, c in zip(early, early[1:], early[2:], strict=False) if b > a and b >= c and b > 0.5)
    assert peaks == 2
    later = [brightness(LedPattern.PAUSED, t) for t in range(1_100, 10_000, 10)]
    assert max(later) - min(later) < 0.2  # calm, not distracting


def test_fault_is_a_hard_blink_unlike_the_smooth_patterns():
    levels = set(round(v, 3) for v in trace(LedPattern.FAULT))
    assert levels == {0.7, 0.02}


def test_gamma_and_ceiling_are_applied():
    cfg = LedConfig(max_brightness=0.5, gamma=2.0)
    assert to_duty(1.0, cfg) == 0.5
    assert to_duty(0.5, cfg) == pytest.approx(0.125)
    assert to_duty(-1, cfg) == 0.0 and to_duty(5, cfg) == 0.5


def test_animator_crossfades_and_goes_idle_on_steady_patterns():
    led = FakeLed()
    animator = LedAnimator(led, LedConfig(max_brightness=1.0, gamma=1.0))
    animator.show(LedPattern.PLAYING)
    time.sleep(0.45)
    count = len(led.values)
    time.sleep(0.25)
    assert len(led.values) == count  # steady: no further writes, no CPU
    ramp = led.values[:count]
    assert ramp[-1] == pytest.approx(PLAYING_LEVEL, abs=0.01)
    assert len(ramp) > 3 and ramp == sorted(ramp)  # a smooth rise, never a snap
    animator.close()
    assert led.values[-1] == 0.0 and led.closed
