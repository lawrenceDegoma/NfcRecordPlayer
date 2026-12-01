"""Playback backends: local mpv (default), Spotify Soloist (opt-in) and a fake for tests."""

from .base import (
    BackendUnavailable,
    MediaUnavailable,
    PlaybackBackend,
    PlaybackError,
    PlaybackStatus,
    PlayerState,
    PlayResult,
    TrackEnded,
    TrackFailed,
)
from .router import PlaybackRouter

__all__ = [
    "BackendUnavailable",
    "MediaUnavailable",
    "PlaybackBackend",
    "PlaybackError",
    "PlaybackRouter",
    "PlaybackStatus",
    "PlayerState",
    "PlayResult",
    "TrackEnded",
    "TrackFailed",
]
