"""Immutable domain models: tag identifiers, records, media references, events and state.

Everything in this module is a plain frozen value. Nothing here performs I/O, so the
state machine and detector can be tested exhaustively without hardware.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TypeAlias

# --------------------------------------------------------------------------- tag UIDs

#: ISO/IEC 14443-3 defines single (4), double (7) and triple (10) size UIDs.
#: NTAG213 stickers use 7-byte UIDs whose first byte is the NXP manufacturer code 0x04.
UID_BYTE_LENGTHS: tuple[int, ...] = (4, 7, 10)

_SEPARATORS = re.compile(r"[\s:\-]")
_HEX = re.compile(r"[0-9A-Fa-f]+")


class InvalidUID(ValueError):
    """Raised when a value cannot be interpreted as an ISO 14443 tag UID."""


def normalize_uid(value: str | bytes | bytearray) -> str:
    """Return the canonical form of a tag UID: uppercase hex, no separators.

    UIDs are byte strings, never integers: byte order and leading zero bytes are
    preserved exactly (``b"\\x00\\x04..."`` stays ``"0004..."``). Accepted text forms
    use ``:``, ``-`` or whitespace between bytes, e.g. ``04:a2:2b:...``.
    """
    if isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
    elif isinstance(value, str):
        text = _SEPARATORS.sub("", value.strip())
        if not text:
            raise InvalidUID("tag UID is empty")
        if not _HEX.fullmatch(text):
            raise InvalidUID("tag UID must contain only hexadecimal digits (0-9, A-F)")
        if len(text) % 2:
            raise InvalidUID("tag UID has an odd number of hex digits (incomplete byte)")
        raw = bytes.fromhex(text)
    else:  # pragma: no cover - defensive, typed callers never hit this
        raise InvalidUID(f"unsupported UID type {type(value).__name__}")
    if len(raw) not in UID_BYTE_LENGTHS:
        raise InvalidUID(f"tag UID is {len(raw)} bytes; ISO 14443 UIDs are 4, 7 or 10 bytes")
    return raw.hex().upper()


def redact_uid(uid: str | None) -> str:
    """Partially mask a canonical UID for logs: ``04A22B7F1C6880`` -> ``04…6880``."""
    if not uid:
        return "-"
    if len(uid) <= 8:
        return f"{uid[:2]}…{uid[-2:]}"
    return f"{uid[:2]}…{uid[-4:]}"


def format_uid(uid: str) -> str:
    """Human-friendly spacing for display to the owner: ``04 A2 2B 7F 1C 68 80``."""
    return " ".join(uid[i : i + 2] for i in range(0, len(uid), 2))


# --------------------------------------------------------------------------- records

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SPOTIFY_TRACK_URI = re.compile(r"^spotify:track:[0-9A-Za-z]{22}$")


class Backend(StrEnum):
    LOCAL = "local"
    SPOTIFY = "spotify"


@dataclass(frozen=True, slots=True)
class MediaRef:
    """What to play: a path relative to the media root, or a Spotify track URI."""

    backend: Backend
    ref: str

    def __str__(self) -> str:
        return f"{self.backend}:{self.ref}"


@dataclass(frozen=True, slots=True)
class Record:
    id: int
    number: int
    slug: str
    artist: str
    title: str
    tag_uid: str | None = None
    preferred_backend: Backend = Backend.LOCAL
    local_file: str | None = None
    spotify_uri: str | None = None
    enabled: bool = True

    @property
    def label(self) -> str:
        return f"{self.number:02d} · {self.artist} — {self.title}"

    def media_ref(self) -> MediaRef | None:
        """The reference for the preferred backend, or ``None`` when unconfigured."""
        if self.preferred_backend is Backend.SPOTIFY:
            return MediaRef(Backend.SPOTIFY, self.spotify_uri) if self.spotify_uri else None
        return MediaRef(Backend.LOCAL, self.local_file) if self.local_file else None


# --------------------------------------------------------------------------- tag resolution


class TagProblem(StrEnum):
    """Why a recognised tag cannot start playback."""

    UNKNOWN_TAG = "unknown_tag"
    RECORD_DISABLED = "record_disabled"
    UNCONFIGURED_MEDIA = "UNCONFIGURED_MEDIA"
    MEDIA_MISSING = "media_missing"
    BACKEND_DISABLED = "backend_disabled"


# --------------------------------------------------------------------------- events
# Events are facts delivered to the serialized engine loop. Producers: the NFC monitor
# thread, GPIO callbacks, playback backends, timers and signal handlers.


@dataclass(frozen=True, slots=True)
class Booted:
    """Startup finished: backends initialised, volume restored."""


@dataclass(frozen=True, slots=True)
class RecordPlaced:
    """Detector: a tag became stable on the platter (optionally replacing another)."""

    uid: str
    replaced: str | None = None


@dataclass(frozen=True, slots=True)
class RecordRemoved:
    """Detector: the tag has been absent for at least the removal grace period."""

    uid: str


@dataclass(frozen=True, slots=True)
class ReaderFault:
    reason: str


@dataclass(frozen=True, slots=True)
class ReaderRecovered:
    pass


@dataclass(frozen=True, slots=True)
class TagPlaced:
    """A placed tag after catalog lookup — the state machine's view of RecordPlaced."""

    uid: str
    record: Record | None
    media: MediaRef | None
    problem: TagProblem | None = None


@dataclass(frozen=True, slots=True)
class ButtonEdge:
    """Raw (undebounced) level change of the encoder push switch."""

    pressed: bool


@dataclass(frozen=True, slots=True)
class ShortPress:
    pass


@dataclass(frozen=True, slots=True)
class HoldFeedback:
    """The button has been held long enough to show shutdown-arming feedback."""

    active: bool


@dataclass(frozen=True, slots=True)
class LongPress:
    pass


@dataclass(frozen=True, slots=True)
class VolumeTurned:
    """Encoder detents: positive is clockwise."""

    steps: int


@dataclass(frozen=True, slots=True)
class TonearmEdge:
    """Raw (undebounced) Hall sensor level: True when the arm rests on the record."""

    down: bool


@dataclass(frozen=True, slots=True)
class TonearmMoved:
    down: bool


@dataclass(frozen=True, slots=True)
class PlaybackEnded:
    play_id: int


@dataclass(frozen=True, slots=True)
class PlaybackFailed:
    play_id: int
    reason: str
    retryable: bool = False


@dataclass(frozen=True, slots=True)
class RetryPlayback:
    play_id: int


@dataclass(frozen=True, slots=True)
class ShutdownRequested:
    """Stop the service. ``poweroff`` also asks the OS to halt (long press)."""

    poweroff: bool
    reason: str = ""


Event: TypeAlias = (
    Booted
    | RecordPlaced
    | RecordRemoved
    | ReaderFault
    | ReaderRecovered
    | TagPlaced
    | ButtonEdge
    | ShortPress
    | HoldFeedback
    | LongPress
    | VolumeTurned
    | TonearmEdge
    | TonearmMoved
    | PlaybackEnded
    | PlaybackFailed
    | RetryPlayback
    | ShutdownRequested
)


# --------------------------------------------------------------------------- console state


class Phase(StrEnum):
    BOOTING = "booting"
    IDLE = "idle"  # no record mounted (EMPTY)
    SELECTED = "selected"  # a record is mounted
    SHUTTING_DOWN = "shutting_down"


class SelectionStatus(StrEnum):
    PLAYING = "playing"
    PAUSED = "paused"
    ENDED = "ended"
    CUED = "cued"  # tonearm gate enabled and the arm is lifted
    UNKNOWN_TAG = "unknown_tag"
    UNCONFIGURED = "unconfigured"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Selection:
    uid: str
    record: Record | None
    media: MediaRef | None
    status: SelectionStatus
    play_id: int = 0
    retries: int = 0
    problem: TagProblem | None = None
    detail: str = ""

    def with_status(self, status: SelectionStatus, **changes: object) -> Selection:
        return replace(self, status=status, **changes)  # type: ignore[arg-type]

    @property
    def describe(self) -> str:
        if self.record is not None:
            return self.record.label
        return f"unknown tag {redact_uid(self.uid)}"


@dataclass(frozen=True, slots=True)
class ConsoleState:
    phase: Phase = Phase.BOOTING
    #: The record currently mounted on the platter (detector says present).
    selection: Selection | None = None
    #: A paused track kept after removal when ``removal_action: pause``.
    parked: Selection | None = None
    volume: int = 40
    reader_ok: bool = True
    tonearm_down: bool = True
    holding: bool = False
    next_play_id: int = 1
