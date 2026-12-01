"""The serialized event loop: every state change happens here, on one thread.

Producers (NFC worker, GPIO callbacks, backends, signal handlers) call :meth:`post`,
which is thread-safe and bounded. The loop turns raw inputs into state-machine events
(debouncing the button, resolving tags against the catalog, mapping backend sessions
to play ids), applies :meth:`StateMachine.transition`, executes the resulting actions
in order, and keeps the LED in sync with the new state.

For tests, :meth:`pump` processes everything that is due *now* without blocking, so a
fake clock can drive the whole console deterministically.
"""

from __future__ import annotations

import heapq
import itertools
import logging
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Protocol

from .controls import ButtonInterpreter, TonearmInterpreter
from .indicators import Indicator
from .models import (
    ButtonEdge,
    ConsoleState,
    Event,
    Phase,
    PlaybackEnded,
    PlaybackFailed,
    RecordPlaced,
    RetryPlayback,
    TagPlaced,
    TonearmEdge,
)
from .playback.base import BackendEvent, PlaybackError, TrackEnded, TrackFailed
from .playback.router import PlaybackRouter
from .state_machine import (
    Action,
    ExitService,
    Log,
    PausePlayback,
    PlayTrack,
    PowerOff,
    ResumePlayback,
    ScheduleRetry,
    SetVolume,
    StateMachine,
    StopPlayback,
    led_pattern_for,
)
from .telemetry import Watchdog

log = logging.getLogger(__name__)

MAX_QUEUE = 256


class VolumeStore(Protocol):
    def load(self) -> int | None: ...
    def save(self, level: int) -> None: ...


class Engine:
    def __init__(
        self,
        *,
        machine: StateMachine,
        state: ConsoleState,
        router: PlaybackRouter,
        resolver: Callable[[str], TagPlaced],
        indicator: Indicator,
        button: ButtonInterpreter,
        tonearm: TonearmInterpreter | None = None,
        volume_store: VolumeStore | None = None,
        volume_save_delay_ms: int = 5_000,
        clock_ms: Callable[[], int] = lambda: time.monotonic_ns() // 1_000_000,
        on_change: Callable[[ConsoleState, Event], None] | None = None,
    ):
        self.machine = machine
        self.state = state
        self.router = router
        self._resolve = resolver
        self.indicator = indicator
        self.button = button
        self.tonearm = tonearm
        self._volume_store = volume_store
        self._save_delay = volume_save_delay_ms
        self._clock = clock_ms
        self._on_change = on_change
        self._queue: queue.Queue[Event | BackendEvent] = queue.Queue(maxsize=MAX_QUEUE)
        self._timers: list[tuple[int, int, object]] = []
        self._seq = itertools.count()
        self._sessions: dict[tuple[str, int], int] = {}
        self._volume_saved = state.volume
        self._save_at: int | None = None
        self._dropped = 0
        self._watchdog = Watchdog()
        self.exit_reason: str | None = None  # "poweroff" | "exit"
        router.set_listener(self.post)
        indicator.show(led_pattern_for(state))

    # ----------------------------------------------------------------- inputs

    def post(self, event: Event | BackendEvent) -> bool:
        """Thread-safe enqueue. Never blocks; drops (and counts) if the queue is full."""
        try:
            self._queue.put_nowait(event)
            return True
        except queue.Full:
            self._dropped += 1
            if self._dropped in (1, 10, 100) or self._dropped % 1000 == 0:
                log.error("event queue full; dropped %d events", self._dropped)
            return False

    @property
    def finished(self) -> bool:
        return self.exit_reason is not None

    # ----------------------------------------------------------------- loop

    def run(self, stop: threading.Event | None = None) -> str:
        """Process events until a shutdown action. Returns the exit reason."""
        while not self.finished and not (stop and stop.is_set()):
            self._watchdog.ping()
            timeout = self._wait_timeout()
            try:
                event = self._queue.get(timeout=timeout)
            except queue.Empty:
                event = None
            if event is not None:
                self.dispatch(event)
            self._run_due()
        return self.exit_reason or "exit"

    def pump(self) -> int:
        """Process everything queued or due at the current clock, without blocking."""
        handled = 0
        while not self.finished:
            self._run_due()
            try:
                event = self._queue.get_nowait()
            except queue.Empty:
                break
            self.dispatch(event)
            handled += 1
        self._run_due()
        return handled

    def _wait_timeout(self) -> float:
        deadline = self._next_deadline()
        cap = 1.0 if self._watchdog.interval_s is None else min(1.0, self._watchdog.interval_s)
        if deadline is None:
            return cap
        return max(0.0, min(cap, (deadline - self._clock()) / 1000))

    def _next_deadline(self) -> int | None:
        candidates = [self._timers[0][0]] if self._timers else []
        for d in (self.button.deadline(), self.tonearm.deadline() if self.tonearm else None, self._save_at):
            if d is not None:
                candidates.append(d)
        return min(candidates) if candidates else None

    def _run_due(self) -> None:
        now = self._clock()
        for out in self.button.poll(now):
            self._apply(out)
        if self.tonearm is not None:
            for out in self.tonearm.poll(now):
                self._apply(out)
        while self._timers and self._timers[0][0] <= now and not self.finished:
            _, _, event = heapq.heappop(self._timers)
            self.dispatch(event)  # type: ignore[arg-type]
        if self._save_at is not None and now >= self._save_at:
            self._persist_volume()

    def call_later(self, delay_ms: int, event: object) -> None:
        heapq.heappush(self._timers, (self._clock() + delay_ms, next(self._seq), event))

    # ----------------------------------------------------------------- dispatch

    def dispatch(self, event: object) -> None:
        now = self._clock()
        match event:
            case ButtonEdge(pressed=pressed):
                for out in self.button.edge(pressed, now):
                    self._apply(out)
            case TonearmEdge(down=down):
                if self.tonearm is not None:
                    for out in self.tonearm.edge(down, now):
                        self._apply(out)
            case RecordPlaced(uid=uid):
                self._apply(self._resolve(uid))
            case TrackEnded(backend=backend, session=session):
                play_id = self._sessions.get((backend, session))
                if play_id is not None:
                    self._apply(PlaybackEnded(play_id))
            case TrackFailed(backend=backend, session=session, reason=reason, retryable=retryable):
                play_id = self._sessions.get((backend, session))
                if play_id is not None:
                    self._apply(PlaybackFailed(play_id, reason, retryable))
            case _:
                self._apply(event)  # type: ignore[arg-type]

    def _apply(self, event: Event) -> None:
        """Run one state-machine step plus any follow-up events it generates."""
        pending: deque[Event] = deque([event])
        while pending and not self.finished:
            ev = pending.popleft()
            before = self.state
            transition = self.machine.transition(before, ev)
            self.state = transition.state
            for action in transition.actions:
                follow_up = self._execute(action)
                if follow_up is not None:
                    pending.append(follow_up)
            if self.state != before:
                self.indicator.show(led_pattern_for(self.state))
                if self._on_change is not None:
                    self._on_change(self.state, ev)

    # ----------------------------------------------------------------- actions

    def _execute(self, action: Action) -> Event | None:
        match action:
            case PlayTrack(play_id=play_id, media=media, label=label):
                try:
                    backend, result = self.router.play(media)
                except PlaybackError as exc:
                    log.warning("could not start %s: %s", label, exc)
                    return PlaybackFailed(play_id, str(exc), exc.retryable)
                self._sessions = {(backend, result.session): play_id}
            case PausePlayback():
                self._guard(self.router.pause, "pause")
            case ResumePlayback():
                self._guard(self.router.resume, "resume")
            case StopPlayback():
                self._sessions.clear()
                self._guard(self.router.stop, "stop")
            case SetVolume(level=level):
                self.router.set_volume(level)
                if level != self._volume_saved:
                    # Throttle SD-card writes: save once the knob has been still a while.
                    self._save_at = self._clock() + self._save_delay
            case ScheduleRetry(play_id=play_id, delay_ms=delay_ms):
                self.call_later(delay_ms, RetryPlayback(play_id))
            case PowerOff():
                self._persist_volume()
                self.exit_reason = "poweroff"
            case ExitService():
                self._persist_volume()
                self.exit_reason = "exit"
            case Log(message=message, level=level):
                getattr(log, level if level in ("debug", "info", "warning", "error") else "info")(message)
        return None

    def _guard(self, fn: Callable[[], None], what: str) -> None:
        try:
            fn()
        except PlaybackError as exc:
            log.warning("%s failed: %s", what, exc)

    def _persist_volume(self) -> None:
        self._save_at = None
        level = self.state.volume
        if self._volume_store is None or level == self._volume_saved:
            return
        try:
            self._volume_store.save(level)
            self._volume_saved = level
            log.debug("volume %d saved", level)
        except Exception as exc:  # a full/read-only SD card must not stop the music
            log.warning("could not save volume: %s", exc)

    # ----------------------------------------------------------------- shutdown

    def drain_shutdown(self) -> None:
        """Called after ``run`` returns: make sure nothing is left playing."""
        if self.state.phase is not Phase.SHUTTING_DOWN:
            self._guard(self.router.stop, "stop")
        self._persist_volume()
