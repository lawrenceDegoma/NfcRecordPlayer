"""The contract every playback backend implements, plus typed errors.

Backends are driven from the engine's single event-loop thread, so calls never race.
Asynchronous happenings (end of track, the player process dying) are reported through
the listener, which only *posts* to the engine queue.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from ..models import MediaRef


class PlaybackError(Exception):
    """Base class. ``retryable`` tells the state machine whether to try again."""

    retryable = False


class MediaUnavailable(PlaybackError):
    """The file is missing/unsafe or the URI is invalid. Retrying won't help."""


class BackendUnavailable(PlaybackError):
    """The player isn't running, isn't paired or didn't answer. Retrying may help."""

    retryable = True


class CommandTimeout(BackendUnavailable):
    pass


class PlayerState(StrEnum):
    IDLE = "idle"
    PLAYING = "playing"
    PAUSED = "paused"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class PlayResult:
    session: int
    ref: MediaRef


@dataclass(frozen=True, slots=True)
class PlaybackStatus:
    backend: str
    state: PlayerState
    ref: MediaRef | None = None
    position_s: float | None = None
    volume: int | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class TrackEnded:
    backend: str
    session: int


@dataclass(frozen=True, slots=True)
class TrackFailed:
    backend: str
    session: int
    reason: str
    retryable: bool = True


BackendEvent = TrackEnded | TrackFailed
Listener = Callable[[BackendEvent], None]


class PlaybackBackend(Protocol):
    name: str

    def set_listener(self, listener: Listener) -> None: ...

    def start(self) -> None:
        """Prepare the backend (spawn/connect). May raise :class:`BackendUnavailable`;
        later calls retry lazily with backoff."""

    def play_track(self, ref: MediaRef, *, from_start: bool = True) -> PlayResult: ...

    def pause(self) -> None: ...

    def resume(self) -> None: ...

    def stop(self) -> None: ...

    def set_volume(self, level: int) -> None:
        """``level`` is 0..100 in backend units (the app enforces its own ceiling)."""

    def get_status(self) -> PlaybackStatus: ...

    def close(self) -> None: ...


class Backoff:
    """Exponential backoff without jitter (deterministic for tests)."""

    def __init__(self, initial_ms: int = 1_000, maximum_ms: int = 60_000):
        self.initial_ms = initial_ms
        self.maximum_ms = maximum_ms
        self._next_delay = initial_ms
        self.not_before_ms = 0

    def failed(self, now_ms: int) -> int:
        delay = self._next_delay
        self.not_before_ms = now_ms + delay
        self._next_delay = min(self.maximum_ms, delay * 2)
        return delay

    def succeeded(self) -> None:
        self._next_delay = self.initial_ms
        self.not_before_ms = 0

    def wait_ms(self, now_ms: int) -> int:
        return max(0, self.not_before_ms - now_ms)
