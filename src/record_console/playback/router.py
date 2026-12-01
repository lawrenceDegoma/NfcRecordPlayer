"""Routes playback commands to the backend that owns the current track.

Guarantees "never two tracks at once": starting a track on one backend first stops
whatever another backend was playing.
"""

from __future__ import annotations

import logging

from ..models import Backend, MediaRef
from .base import BackendEvent, BackendUnavailable, Listener, PlaybackBackend, PlaybackError, PlayResult

log = logging.getLogger(__name__)


class PlaybackRouter:
    def __init__(self, backends: dict[Backend, PlaybackBackend]):
        self.backends = backends
        self._active: Backend | None = None
        self._listener: Listener | None = None
        for backend in backends.values():
            backend.set_listener(self._relay)

    def set_listener(self, listener: Listener) -> None:
        self._listener = listener

    def _relay(self, event: BackendEvent) -> None:
        if self._listener is not None:
            self._listener(event)

    def start(self) -> None:
        for kind, backend in self.backends.items():
            try:
                backend.start()
            except PlaybackError as exc:
                # Not fatal: a missing Spotify pairing must never block local playback.
                log.warning("%s backend not ready yet: %s", kind.value, exc)

    def backend_for(self, kind: Backend) -> PlaybackBackend:
        backend = self.backends.get(kind)
        if backend is None:
            raise BackendUnavailable(f"the {kind.value} backend is disabled in the config")
        return backend

    def play(self, media: MediaRef) -> tuple[str, PlayResult]:
        backend = self.backend_for(media.backend)
        if self._active is not None and self._active is not media.backend:
            self._safe(self._active, "stop")
        self._active = media.backend
        return backend.name, backend.play_track(media, from_start=True)

    def pause(self) -> None:
        if self._active is not None:
            self.backend_for(self._active).pause()

    def resume(self) -> None:
        if self._active is not None:
            self.backend_for(self._active).resume()

    def stop(self) -> None:
        if self._active is not None:
            self._safe(self._active, "stop")
            self._active = None

    def set_volume(self, level: int) -> None:
        for kind in self.backends:
            self._safe(kind, "set_volume", level)

    def close(self) -> None:
        for kind in self.backends:
            self._safe(kind, "close")

    def _safe(self, kind: Backend, method: str, *args: object) -> None:
        try:
            getattr(self.backends[kind], method)(*args)
        except PlaybackError as exc:
            log.warning("%s.%s failed: %s", kind.value, method, exc)
