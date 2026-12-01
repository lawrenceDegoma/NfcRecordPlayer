"""Deterministic in-memory backend for tests and the laptop simulator."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import MediaRef
from .base import (
    BackendUnavailable,
    Listener,
    PlaybackError,
    PlaybackStatus,
    PlayerState,
    PlayResult,
    TrackEnded,
    TrackFailed,
)


@dataclass
class FakeBackend:
    name: str = "fake"
    calls: list[tuple] = field(default_factory=list)
    state: PlayerState = PlayerState.IDLE
    ref: MediaRef | None = None
    volume: int | None = None
    session: int = 0
    closed: bool = False
    #: Exceptions raised by the next ``play_track`` calls, in order.
    fail_queue: list[PlaybackError] = field(default_factory=list)
    _listener: Listener | None = None

    def set_listener(self, listener: Listener) -> None:
        self._listener = listener

    def start(self) -> None:
        self.calls.append(("start",))

    def play_track(self, ref: MediaRef, *, from_start: bool = True) -> PlayResult:
        self.calls.append(("play", ref.ref))
        if self.fail_queue:
            raise self.fail_queue.pop(0)
        self.session += 1
        self.state = PlayerState.PLAYING
        self.ref = ref
        return PlayResult(self.session, ref)

    def pause(self) -> None:
        self.calls.append(("pause",))
        if self.state is PlayerState.PLAYING:
            self.state = PlayerState.PAUSED

    def resume(self) -> None:
        self.calls.append(("resume",))
        if self.state is PlayerState.PAUSED:
            self.state = PlayerState.PLAYING

    def stop(self) -> None:
        self.calls.append(("stop",))
        self.state = PlayerState.IDLE
        self.ref = None

    def set_volume(self, level: int) -> None:
        self.calls.append(("volume", level))
        self.volume = level

    def get_status(self) -> PlaybackStatus:
        return PlaybackStatus(self.name, self.state, self.ref, volume=self.volume)

    def close(self) -> None:
        self.calls.append(("close",))
        self.closed = True
        self.state = PlayerState.IDLE

    # ----------------------------------------------------------------- test hooks

    def finish(self) -> None:
        """Simulate the current track reaching its natural end."""
        if self.state in (PlayerState.PLAYING, PlayerState.PAUSED) and self._listener:
            self.state = PlayerState.IDLE
            self._listener(TrackEnded(self.name, self.session))

    def crash(self, reason: str = "player process exited") -> None:
        """Simulate the player dying mid-track."""
        if self._listener:
            self.state = PlayerState.UNAVAILABLE
            self._listener(TrackFailed(self.name, self.session, reason))

    def fail_next(self, error: PlaybackError | None = None) -> None:
        self.fail_queue.append(error or BackendUnavailable("simulated outage"))

    def names(self) -> list[str]:
        """Just the verbs of every call, e.g. ``['volume', 'play', 'stop']``."""
        return [c[0] for c in self.calls]
