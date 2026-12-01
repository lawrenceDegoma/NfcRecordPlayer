"""Rotary encoder, push button and optional tonearm Hall sensor.

The interpretation logic (quadrature decoding, debouncing, short/long press) is pure
and clock-driven so it can be unit tested with synthetic edge sequences. Thin adapters
connect it to gpiozero on the Pi, or to a simulator on a laptop.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .config import ControlsConfig, EncoderMode, PinsConfig, TonearmConfig
from .models import ButtonEdge, Event, HoldFeedback, LongPress, ShortPress, TonearmEdge, TonearmMoved, VolumeTurned

log = logging.getLogger(__name__)

# --------------------------------------------------------------------------- quadrature

# Table-driven Gray-code decoders (after Ben Buxton's well-known design). Input is the
# raw level pair ``(A << 1) | B`` with pull-ups, so a detent rests at 0b11. Clockwise
# follows the EC11 datasheet convention: A leads B. Only a complete, valid sequence of
# transitions emits a step, which makes contact chatter self-cancelling: a bounce
# just moves back and forth between two adjacent states.
_CW, _CCW = 0x10, 0x20

# Full step — one detent per complete cycle. CW in (A, B): 11 → 01 → 00 → 10 → 11.
_FS_START, _FS_CW_FINAL, _FS_CW_BEGIN, _FS_CW_NEXT, _FS_CCW_BEGIN, _FS_CCW_FINAL, _FS_CCW_NEXT = range(7)
_FULL_STEP = (
    (_FS_START, _FS_CW_BEGIN, _FS_CCW_BEGIN, _FS_START),
    (_FS_CW_NEXT, _FS_START, _FS_CW_FINAL, _FS_START | _CW),
    (_FS_CW_NEXT, _FS_CW_BEGIN, _FS_START, _FS_START),
    (_FS_CW_NEXT, _FS_CW_BEGIN, _FS_CW_FINAL, _FS_START),
    (_FS_CCW_NEXT, _FS_START, _FS_CCW_BEGIN, _FS_START),
    (_FS_CCW_NEXT, _FS_CCW_FINAL, _FS_START, _FS_START | _CCW),
    (_FS_CCW_NEXT, _FS_CCW_FINAL, _FS_CCW_BEGIN, _FS_START),
)

# Half step — detents at both 11 and 00.
_HS_START, _HS_CCW_BEGIN, _HS_CW_BEGIN, _HS_START_M, _HS_CW_BEGIN_M, _HS_CCW_BEGIN_M = range(6)
_HALF_STEP = (
    (_HS_START_M, _HS_CW_BEGIN, _HS_CCW_BEGIN, _HS_START),
    (_HS_START_M | _CCW, _HS_START, _HS_CCW_BEGIN, _HS_START),
    (_HS_START_M | _CW, _HS_CW_BEGIN, _HS_START, _HS_START),
    (_HS_START_M, _HS_CCW_BEGIN_M, _HS_CW_BEGIN_M, _HS_START),
    (_HS_START_M, _HS_START_M, _HS_CW_BEGIN_M, _HS_START | _CW),
    (_HS_START_M, _HS_CCW_BEGIN_M, _HS_START_M, _HS_START | _CCW),
)


class QuadratureDecoder:
    """Feed raw A/B levels on every edge; returns +1 (CW), -1 (CCW) or 0 per call."""

    def __init__(self, mode: EncoderMode = EncoderMode.FULL_STEP, *, reverse: bool = False):
        self._table = _FULL_STEP if mode is EncoderMode.FULL_STEP else _HALF_STEP
        self._state = 0
        self._sign = -1 if reverse else 1

    def update(self, a: int, b: int) -> int:
        pins = ((a & 1) << 1) | (b & 1)
        self._state = self._table[self._state & 0x0F][pins]
        direction = self._state & 0x30
        if direction == _CW:
            return self._sign
        if direction == _CCW:
            return -self._sign
        return 0


# --------------------------------------------------------------------------- debouncing


class Debouncer:
    """Accepts a level only after it has been stable for ``settle_ms``.

    Edges reset the settle timer; :meth:`poll` must be called at :meth:`deadline`
    (the engine schedules this). The accepted transition is timestamped at the first
    edge of the final stable run, so press durations aren't skewed by the settle time.
    """

    def __init__(self, settle_ms: int, initial: bool = False):
        self.settle_ms = settle_ms
        self.level = initial
        self._raw = initial
        self._raw_since = 0

    def edge(self, level: bool, now_ms: int) -> None:
        if level != self._raw:
            self._raw = level
            self._raw_since = now_ms

    def poll(self, now_ms: int) -> int | None:
        """If a change has settled, accept it and return when it started."""
        if self._raw != self.level and now_ms - self._raw_since >= self.settle_ms:
            self.level = self._raw
            return self._raw_since
        return None

    def deadline(self) -> int | None:
        return self._raw_since + self.settle_ms if self._raw != self.level else None


# --------------------------------------------------------------------------- button


class ButtonInterpreter:
    """Debounced press/release → ShortPress, HoldFeedback, LongPress.

    * Released before ``long_press_ms`` → one ``ShortPress`` (on release).
    * Held ``hold_feedback_ms`` → ``HoldFeedback(True)`` so the LED can warn that a
      shutdown is coming; releasing early sends ``HoldFeedback(False)``.
    * Held ``long_press_ms`` → exactly one ``LongPress`` *while still held*; the
      eventual release produces nothing (never a stray short press).
    """

    def __init__(self, *, debounce_ms: int = 25, long_press_ms: int = 3_000, hold_feedback_ms: int = 1_000):
        self.long_press_ms = long_press_ms
        self.hold_feedback_ms = hold_feedback_ms
        self._debounce = Debouncer(debounce_ms)
        self._pressed_at: int | None = None
        self._feedback = False
        self._long_fired = False

    @classmethod
    def from_config(cls, controls: ControlsConfig) -> ButtonInterpreter:
        return cls(
            debounce_ms=controls.button_debounce_ms,
            long_press_ms=controls.long_press_shutdown_ms,
            hold_feedback_ms=controls.hold_feedback_ms,
        )

    @property
    def pressed(self) -> bool:
        return self._debounce.level

    def edge(self, pressed: bool, now_ms: int) -> list[Event]:
        self._debounce.edge(pressed, now_ms)
        return self.poll(now_ms)

    def poll(self, now_ms: int) -> list[Event]:
        out: list[Event] = []
        since = self._debounce.poll(now_ms)
        if since is not None:
            if self._debounce.level:
                self._pressed_at = since
                self._feedback = False
                self._long_fired = False
            else:
                if self._feedback:
                    out.append(HoldFeedback(False))
                if not self._long_fired:
                    out.append(ShortPress())
                self._pressed_at = None
                self._feedback = False
        if self._pressed_at is not None and not self._long_fired:
            held = now_ms - self._pressed_at
            if held >= self.hold_feedback_ms and not self._feedback:
                self._feedback = True
                out.append(HoldFeedback(True))
            if held >= self.long_press_ms:
                self._long_fired = True
                self._feedback = False
                out.append(LongPress())
        return out

    def deadline(self) -> int | None:
        candidates = [d for d in (self._debounce.deadline(),) if d is not None]
        if self._pressed_at is not None and not self._long_fired:
            step = self.long_press_ms if self._feedback else self.hold_feedback_ms
            candidates.append(self._pressed_at + step)
        return min(candidates) if candidates else None


class TonearmInterpreter:
    """Debounced Hall sensor → ``TonearmMoved`` on each settled change."""

    def __init__(self, debounce_ms: int = 60, initial_down: bool = False):
        self._debounce = Debouncer(debounce_ms, initial=initial_down)

    @property
    def down(self) -> bool:
        return self._debounce.level

    def edge(self, down: bool, now_ms: int) -> list[Event]:
        self._debounce.edge(down, now_ms)
        return self.poll(now_ms)

    def poll(self, now_ms: int) -> list[Event]:
        if self._debounce.poll(now_ms) is not None:
            return [TonearmMoved(self._debounce.level)]
        return []

    def deadline(self) -> int | None:
        return self._debounce.deadline()


# --------------------------------------------------------------------------- adapters

Post = Callable[[Event], object]


class ControlsAdapter(Protocol):
    def start(self, post: Post) -> None: ...
    def close(self) -> None: ...


@dataclass
class SimulatedControls:
    """In-process stand-in used by ``run --simulate`` and the end-to-end tests."""

    _post: Post | None = None

    def start(self, post: Post) -> None:
        self._post = post

    def close(self) -> None:
        self._post = None

    def _emit(self, event: Event) -> None:
        if self._post is not None:
            self._post(event)

    def turn(self, steps: int) -> None:
        self._emit(VolumeTurned(steps))

    def button(self, pressed: bool) -> None:
        self._emit(ButtonEdge(pressed))

    def tonearm(self, down: bool) -> None:
        self._emit(TonearmEdge(down))


class GpioControls:
    """gpiozero adapter. Callbacks run on gpiozero's thread and only *post* events."""

    def __init__(self, pins: PinsConfig, controls: ControlsConfig, tonearm: TonearmConfig):
        self._pins = pins
        self._controls = controls
        self._tonearm_cfg = tonearm
        self._decoder = QuadratureDecoder(controls.encoder_mode, reverse=controls.encoder_reverse)
        self._lock = threading.Lock()
        self._devices: list[object] = []

    def start(self, post: Post) -> None:
        from gpiozero import DigitalInputDevice  # imported lazily: Pi-only dependency

        # Pull-ups everywhere: the EC11 commons and the push switch go to ground.
        # bounce_time is left off on purpose — debouncing happens in software above.
        a = DigitalInputDevice(self._pins.encoder_a, pull_up=True)
        b = DigitalInputDevice(self._pins.encoder_b, pull_up=True)
        button = DigitalInputDevice(self._pins.encoder_button, pull_up=True)
        self._devices += [a, b, button]

        def on_rotate() -> None:
            with self._lock:  # A and B callbacks may interleave
                # gpiozero reports *active* (pulled low) as 1; the decoder wants raw levels.
                step = self._decoder.update(1 - a.value, 1 - b.value)
            if step:
                post(VolumeTurned(step))

        for dev in (a, b):
            dev.when_activated = on_rotate
            dev.when_deactivated = on_rotate
        button.when_activated = lambda: post(ButtonEdge(True))
        button.when_deactivated = lambda: post(ButtonEdge(False))

        if self._tonearm_cfg.enabled:
            hall = DigitalInputDevice(
                self._pins.tonearm_hall,
                pull_up=self._tonearm_cfg.active_low,
            )
            self._devices.append(hall)
            hall.when_activated = lambda: post(TonearmEdge(True))
            hall.when_deactivated = lambda: post(TonearmEdge(False))
            post(TonearmEdge(bool(hall.is_active)))  # report the arm's position at boot
        log.info(
            "controls ready",
            extra={
                "fields": {
                    "encoder": f"GPIO{self._pins.encoder_a}/{self._pins.encoder_b}",
                    "button": f"GPIO{self._pins.encoder_button}",
                    "tonearm": self._tonearm_cfg.enabled,
                }
            },
        )

    def close(self) -> None:
        for dev in self._devices:
            try:
                dev.close()  # type: ignore[attr-defined]
            except Exception:  # pragma: no cover - best effort on shutdown
                log.debug("error closing GPIO device", exc_info=True)
        self._devices.clear()
