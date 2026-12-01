"""The single warm-white status LED.

Each pattern is a pure function of time (``brightness(pattern, t_ms)``) in perceptual
units, so patterns can be unit tested and previewed without hardware. A small animator
thread renders them with gamma correction, crossfades between patterns so nothing ever
snaps, and goes fully idle while a steady pattern is shown.

======================  ===========================================================
Pattern                 Look (single-colour LED)
======================  ===========================================================
``booting``             slow warm breathing, 3 s
``ready``               steady dim glow
``playing``             steady, brighter glow
``paused``              two soft pulses, then a slow, shallow breath
``attention``           three quick flashes every 3 s (unknown / unconfigured record)
``fault``               hard on/off blink, 1 s each (reader or playback fault)
``hold``                rising glow while the knob is held (shutdown arming)
``shutdown``            rapid pulse until the service exits, then off
======================  ===========================================================
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable
from typing import Protocol

from .config import LedConfig
from .state_machine import LedPattern

log = logging.getLogger(__name__)

READY_LEVEL = 0.18
PLAYING_LEVEL = 0.55
CROSSFADE_MS = 280
FRAME_MS = 20

STEADY = {LedPattern.READY, LedPattern.PLAYING, LedPattern.OFF}


def _breath(t_ms: float, period_ms: float, low: float, high: float) -> float:
    """Raised-cosine breathing that starts at ``low``."""
    phase = (t_ms % period_ms) / period_ms
    return low + (high - low) * (0.5 - 0.5 * math.cos(2 * math.pi * phase))


def _bump(t_ms: float, width_ms: float) -> float:
    """A single smooth 0→1→0 pulse over ``width_ms``."""
    if not 0 <= t_ms <= width_ms:
        return 0.0
    return math.sin(math.pi * t_ms / width_ms) ** 2


def brightness(pattern: LedPattern, t_ms: float, *, hold_ramp_ms: float = 2_000) -> float:
    """Perceptual brightness (0..1) of ``pattern`` ``t_ms`` after it started."""
    t = max(0.0, t_ms)
    match pattern:
        case LedPattern.OFF:
            return 0.0
        case LedPattern.READY:
            return READY_LEVEL
        case LedPattern.PLAYING:
            return PLAYING_LEVEL
        case LedPattern.BOOTING:
            return _breath(t, 3_000, 0.04, 0.70)
        case LedPattern.PAUSED:
            if t < 1_100:  # two soft pulses
                return READY_LEVEL + (0.62 - READY_LEVEL) * max(_bump(t, 450), _bump(t - 550, 450))
            return READY_LEVEL + 0.08 * math.sin(2 * math.pi * (t - 1_100) / 4_000)
        case LedPattern.ATTENTION:
            cycle = t % 3_000
            if cycle < 720 and (cycle // 120) % 2 == 0:
                return 0.85
            return READY_LEVEL
        case LedPattern.FAULT:
            return 0.70 if (t % 2_000) < 1_000 else 0.02
        case LedPattern.HOLD:
            progress = min(1.0, t / max(1.0, hold_ramp_ms))
            return READY_LEVEL + (0.90 - READY_LEVEL) * (progress**1.5)
        case LedPattern.SHUTDOWN:
            return _breath(t, 500, 0.05, 0.85)
    return 0.0  # pragma: no cover


def to_duty(level: float, cfg: LedConfig) -> float:
    """Perceptual level → PWM duty cycle (gamma + owner-configured ceiling)."""
    level = min(1.0, max(0.0, level))
    return cfg.max_brightness * (level**cfg.gamma)


# --------------------------------------------------------------------------- drivers


class LedDriver(Protocol):
    def set(self, duty: float) -> None: ...
    def close(self) -> None: ...


class GpioLed:
    """gpiozero PWMLED. GPIO25 has no hardware PWM, so lgpio's software PWM is used;
    a few hundred Hz keeps it flicker-free at low duty cycles."""

    def __init__(self, pin: int, cfg: LedConfig):
        from gpiozero import PWMLED  # lazy: Pi-only dependency

        self._led = PWMLED(pin, active_high=cfg.active_high, initial_value=0, frequency=cfg.pwm_frequency_hz)

    def set(self, duty: float) -> None:
        self._led.value = duty

    def close(self) -> None:
        self._led.value = 0
        self._led.close()


class FakeLed:
    """Records every duty cycle written (tests, simulation)."""

    def __init__(self) -> None:
        self.values: list[float] = []
        self.closed = False

    def set(self, duty: float) -> None:
        self.values.append(duty)

    def close(self) -> None:
        self.closed = True


# --------------------------------------------------------------------------- indicators


class Indicator(Protocol):
    def show(self, pattern: LedPattern) -> None: ...
    def close(self) -> None: ...


class RecordingIndicator:
    """Keeps the sequence of requested patterns; used by tests and the simulator."""

    def __init__(self, on_change: Callable[[LedPattern], None] | None = None) -> None:
        self.history: list[LedPattern] = []
        self.closed = False
        self._on_change = on_change

    @property
    def current(self) -> LedPattern | None:
        return self.history[-1] if self.history else None

    def show(self, pattern: LedPattern) -> None:
        if self.current is not pattern:
            self.history.append(pattern)
            if self._on_change:
                self._on_change(pattern)

    def close(self) -> None:
        self.closed = True


class LedAnimator:
    """Background renderer for a real LED. ``show()`` is cheap and thread-safe."""

    def __init__(
        self,
        driver: LedDriver,
        cfg: LedConfig,
        *,
        hold_ramp_ms: float = 2_000,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._driver = driver
        self._cfg = cfg
        self._hold_ramp_ms = hold_ramp_ms
        self._clock = clock
        self._cond = threading.Condition()
        self._pattern = LedPattern.OFF
        self._started = clock()
        self._from_level = 0.0
        self._level = 0.0
        self._last_duty = -1.0
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="led", daemon=True)
        self._thread.start()

    def show(self, pattern: LedPattern) -> None:
        with self._cond:
            if pattern is self._pattern:
                return
            self._from_level = self._level
            self._pattern = pattern
            self._started = self._clock()
            self._cond.notify()

    def close(self) -> None:
        with self._cond:
            self._stop = True
            self._cond.notify()
        self._thread.join(timeout=2)
        try:
            self._driver.set(0.0)
        finally:
            self._driver.close()

    def _frame(self) -> tuple[float, bool]:
        """Compute the current level; returns (level, animating)."""
        elapsed_ms = (self._clock() - self._started) * 1_000
        target = brightness(self._pattern, elapsed_ms, hold_ramp_ms=self._hold_ramp_ms)
        fading = elapsed_ms < CROSSFADE_MS
        if fading:
            k = elapsed_ms / CROSSFADE_MS
            k = k * k * (3 - 2 * k)  # smoothstep
            target = self._from_level + (target - self._from_level) * k
        return target, fading or self._pattern not in STEADY

    def _run(self) -> None:
        try:
            while True:
                with self._cond:
                    if self._stop:
                        return
                    level, animating = self._frame()
                    self._level = level
                duty = to_duty(level, self._cfg)
                if abs(duty - self._last_duty) > 0.001:
                    self._driver.set(duty)
                    self._last_duty = duty
                with self._cond:
                    if self._stop:
                        return
                    # Steady patterns sleep until the next show(): zero CPU while idle.
                    self._cond.wait(timeout=FRAME_MS / 1_000 if animating else None)
        except Exception:  # pragma: no cover - never let the LED kill the service
            log.exception("LED animator stopped")
