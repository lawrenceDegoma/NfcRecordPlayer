"""Turn noisy NFC polls into clean "record placed / record removed" events.

The detector is a pure, clock-driven state machine: feed it one observation per poll
(``uid`` or ``None``) with a monotonic timestamp and it returns the events that the
observation confirms. It never looks at wall-clock time and performs no I/O.

Physical states
---------------
``EMPTY``             nothing confirmed on the platter
``CANDIDATE(uid)``    a tag has been read, not yet ``stable_reads`` times
``PRESENT(uid)``      confirmed; the latest poll read it
``REMOVAL_PENDING``   confirmed, but recent polls missed it (antenna dropout, magnet
                      interference, or the record really is being lifted)
``FAULT``             the reader is disconnected; timers are frozen

Transition rules
----------------
* A tag is confirmed after ``stable_reads`` reads of the same UID. Misses shorter than
  ``removal_grace_ms`` don't reset the count; a *different* UID does.
* A different UID replaces the current record only once it is confirmed **and** has
  been seen for at least ``swap_grace_ms``. While the current record keeps being
  read, a stray candidate is discarded, so a second tag waved nearby can't hijack it.
* A confirmed tag is removed once it has gone unread for ``removal_grace_ms``.
* After a reader fault the confirmed tag (if any) gets a fresh grace period, so a
  record lifted during the outage is still noticed without restarting one that stayed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .models import RecordPlaced, RecordRemoved


class DetectorPhase(StrEnum):
    EMPTY = "EMPTY"
    CANDIDATE = "CANDIDATE"
    PRESENT = "PRESENT"
    REMOVAL_PENDING = "REMOVAL_PENDING"
    FAULT = "FAULT"


@dataclass(frozen=True, slots=True)
class DetectorSettings:
    stable_reads: int = 3
    removal_grace_ms: int = 650
    swap_grace_ms: int = 150

    @classmethod
    def from_config(cls, nfc: object) -> DetectorSettings:
        return cls(
            stable_reads=nfc.stable_reads,
            removal_grace_ms=nfc.removal_grace_ms,
            swap_grace_ms=nfc.swap_grace_ms,
        )


@dataclass(slots=True)
class _Candidate:
    uid: str
    reads: int
    first_seen: int
    last_seen: int


DetectorEvent = RecordPlaced | RecordRemoved


class TagDetector:
    def __init__(self, settings: DetectorSettings | None = None):
        self.settings = settings or DetectorSettings()
        self._current: str | None = None
        self._current_last_seen = 0
        self._candidate: _Candidate | None = None
        self._missed_last_poll = False
        self._fault = False

    # ------------------------------------------------------------------ inspection

    @property
    def current(self) -> str | None:
        """The confirmed UID on the platter, if any."""
        return self._current

    @property
    def phase(self) -> DetectorPhase:
        if self._fault:
            return DetectorPhase.FAULT
        if self._current is not None:
            return DetectorPhase.REMOVAL_PENDING if self._missed_last_poll else DetectorPhase.PRESENT
        if self._candidate is not None:
            return DetectorPhase.CANDIDATE
        return DetectorPhase.EMPTY

    # ------------------------------------------------------------------ inputs

    def observe(self, now_ms: int, uid: str | None) -> list[DetectorEvent]:
        """Process one poll result. ``uid`` must already be normalized."""
        if self._fault:
            self.recover(now_ms)
        events: list[DetectorEvent] = []
        s = self.settings

        if uid is not None and uid == self._current:
            self._current_last_seen = now_ms
            self._missed_last_poll = False
            self._candidate = None  # the mounted record wins over any stray read
            return events

        if uid is None:
            self._missed_last_poll = True
            if self._candidate and now_ms - self._candidate.last_seen >= s.removal_grace_ms:
                self._candidate = None
        else:
            c = self._candidate
            if c is not None and c.uid == uid:
                c.reads += 1
                c.last_seen = now_ms
            else:
                self._candidate = c = _Candidate(uid, 1, now_ms, now_ms)

        # The mounted record times out independently of whatever else is being read.
        if self._current is not None and now_ms - self._current_last_seen >= s.removal_grace_ms:
            events.append(RecordRemoved(self._current))
            self._current = None
            self._missed_last_poll = False

        c = self._candidate
        if c is not None and c.last_seen == now_ms and self._confirmed(c, now_ms):
            replaced = self._current
            self._current = c.uid
            self._current_last_seen = now_ms
            self._missed_last_poll = False
            self._candidate = None
            events.append(RecordPlaced(c.uid, replaced=replaced))
        return events

    def fault(self) -> None:
        """The reader stopped responding. Freeze timers until it recovers."""
        self._fault = True
        self._candidate = None

    def recover(self, now_ms: int) -> None:
        """The reader is back: give the confirmed tag a fresh removal grace period."""
        self._fault = False
        if self._current is not None:
            self._current_last_seen = now_ms
            self._missed_last_poll = True

    def reset(self) -> None:
        self.__init__(self.settings)  # type: ignore[misc]

    # ------------------------------------------------------------------ helpers

    def _confirmed(self, c: _Candidate, now_ms: int) -> bool:
        if c.reads < self.settings.stable_reads:
            return False
        if self._current is None:
            return True
        return now_ms - c.first_seen >= self.settings.swap_grace_ms
