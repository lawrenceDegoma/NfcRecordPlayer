"""Optional Spotify playback through Spotify Soloist's localhost WebSocket API.

Grounded in the official reference (developer.spotify.com/documentation/soloist):

* Messages are JSON text frames. Commands are ``{"type": "command", "command": …}``.
* Accepted control commands answer ``{"type": "command_result", "command": …}``;
  failures answer ``{"type": "error", "message": …}``. There is **no request id**, so
  this client keeps exactly one command in flight at a time.
* On connect the server sends ``auth_state``; ``playback_state``/``track_changed``/
  ``playback_changed`` events describe what is playing.
* ``play`` without ``uri`` resumes. There is no ``stop`` command — we pause.
* There is no "track finished" event and no documented way to disable autoplay over
  the WebSocket. We therefore turn shuffle and both repeat flags off before every
  play, and enforce single-track behaviour with a **controlled stop**: as soon as the
  player moves to a different item (``track_changed``) or goes ``idle`` after our
  track started, we pause and report end-of-track. A fraction of a second of the
  following track may be audible; this limitation is documented in docs/SPOTIFY.md.

Security: the WebSocket API has no authentication, TLS or Origin checks. The URL is
validated to be loopback-only (config.py) and is never proxied anywhere.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from ..config import SpotifyConfig, is_loopback_ws_url
from ..models import SPOTIFY_TRACK_URI, Backend, MediaRef
from .base import (
    BackendUnavailable,
    Backoff,
    CommandTimeout,
    Listener,
    MediaUnavailable,
    PlaybackError,
    PlaybackStatus,
    PlayerState,
    PlayResult,
    TrackEnded,
    TrackFailed,
)

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- transport


class Transport(Protocol):
    """A connected WebSocket carrying JSON text frames."""

    def send(self, message: dict[str, Any]) -> None: ...

    def recv(self, timeout_s: float) -> dict[str, Any] | None:
        """Next message, ``None`` on timeout. Raises ``ConnectionError`` when closed."""

    def close(self) -> None: ...


class WebSocketTransport:
    """``websockets`` sync client (install the ``spotify`` extra)."""

    def __init__(self, url: str, open_timeout_s: float):
        if not is_loopback_ws_url(url):  # defence in depth; config already checks
            raise BackendUnavailable("refusing to connect to a non-loopback Soloist URL")
        try:
            from websockets.sync.client import connect
        except ImportError:  # pragma: no cover - depends on installed extras
            raise BackendUnavailable("the 'websockets' package is not installed (pip install '.[spotify]')") from None
        try:
            self._ws = connect(url, open_timeout=open_timeout_s, max_size=2**20)
        except Exception as exc:  # websockets raises a variety of OSError subclasses
            raise BackendUnavailable(f"cannot reach Soloist at {url}: {exc}") from None

    def send(self, message: dict[str, Any]) -> None:
        try:
            self._ws.send(json.dumps(message))
        except Exception as exc:
            raise ConnectionError(str(exc)) from None

    def recv(self, timeout_s: float) -> dict[str, Any] | None:
        try:
            raw = self._ws.recv(timeout=timeout_s)
        except TimeoutError:
            return None
        except Exception as exc:
            raise ConnectionError(str(exc)) from None
        try:
            message = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        return message if isinstance(message, dict) else {}

    def close(self) -> None:
        try:
            self._ws.close()
        except Exception:
            pass


# --------------------------------------------------------------------------- backend


class SoloistBackend:
    name = "spotify"

    def __init__(
        self,
        cfg: SpotifyConfig,
        *,
        transport_factory: Callable[[], Transport] | None = None,
        clock_ms: Callable[[], int] = lambda: time.monotonic_ns() // 1_000_000,
    ):
        self._cfg = cfg
        self._timeout_s = cfg.command_timeout_ms / 1000
        self._factory = transport_factory or (lambda: WebSocketTransport(cfg.ws_url, self._timeout_s))
        self._clock_ms = clock_ms
        self._backoff = Backoff(2_000, 120_000)
        self._listener: Listener | None = None
        self._transport: Transport | None = None
        self._reader: threading.Thread | None = None
        self._cond = threading.Condition()
        self._reply: dict[str, Any] | None = None
        self._awaiting: str | None = None
        self._command_lock = threading.Lock()
        self._logged_in = False
        self._active_device = False
        self._status = "idle"
        self._volume: int | None = None
        self._session = 0
        self._current: _Expectation | None = None
        self._closing = False

    # ----------------------------------------------------------------- lifecycle

    def set_listener(self, listener: Listener) -> None:
        self._listener = listener

    def start(self) -> None:
        self._ensure_connected()

    def close(self) -> None:
        self._closing = True
        self._disconnect()

    def _ensure_connected(self) -> None:
        if self._transport is not None:
            return
        wait = self._backoff.wait_ms(self._clock_ms())
        if wait:
            raise BackendUnavailable(f"Soloist reconnect backoff: next attempt in {wait / 1000:.0f}s")
        try:
            transport = self._factory()
        except BackendUnavailable:
            self._backoff.failed(self._clock_ms())
            raise
        self._transport = transport
        self._closing = False
        self._reader = threading.Thread(target=self._read_loop, args=(transport,), name="soloist", daemon=True)
        self._reader.start()
        # The server greets every client with auth_state.
        deadline = time.monotonic() + self._timeout_s
        with self._cond:
            while not self._logged_in and time.monotonic() < deadline and self._transport is transport:
                self._cond.wait(timeout=0.05)
        if not self._logged_in:
            self._disconnect()
            self._backoff.failed(self._clock_ms())
            raise BackendUnavailable("Soloist is running but not paired with a Spotify account")
        self._backoff.succeeded()

    def _disconnect(self) -> None:
        transport, self._transport = self._transport, None
        if transport is not None:
            transport.close()
        with self._cond:
            self._logged_in = False
            self._cond.notify_all()

    # ----------------------------------------------------------------- commands

    def _command(self, command: str, **fields: Any) -> None:
        """Send one control command and wait for its ``command_result``/``error``."""
        self._ensure_connected()
        with self._command_lock:
            transport = self._transport
            if transport is None:
                raise BackendUnavailable("Soloist disconnected")
            with self._cond:
                self._reply = None
                self._awaiting = command
            try:
                transport.send({"type": "command", "command": command, **fields})
            except ConnectionError as exc:
                self._disconnect()
                raise BackendUnavailable(f"Soloist connection lost: {exc}") from None
            deadline = time.monotonic() + self._timeout_s
            with self._cond:
                while self._reply is None and self._transport is transport:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        self._awaiting = None
                        raise CommandTimeout(f"Soloist did not acknowledge {command!r}")
                    self._cond.wait(timeout=remaining)
                reply, self._reply, self._awaiting = self._reply, None, None
            if reply is None:
                raise BackendUnavailable("Soloist connection closed")
            if reply.get("type") == "error":
                raise PlaybackError(f"Soloist rejected {command!r}: {reply.get('message', 'unknown error')}")

    def play_track(self, ref: MediaRef, *, from_start: bool = True) -> PlayResult:
        if ref.backend is not Backend.SPOTIFY or not SPOTIFY_TRACK_URI.fullmatch(ref.ref):
            raise MediaUnavailable("not a spotify:track URI")
        self._ensure_connected()
        if not self._active_device:
            self._command("activate")
        # Documented "repeat off" sequence, plus shuffle off: a single never continues.
        self._command("set_shuffle", enabled=False)
        self._command("set_repeat_track", enabled=False)
        self._command("set_repeat_context", enabled=False)
        with self._cond:
            self._session += 1
            session = self._session
            self._current = _Expectation(session, ref)
        self._command("play", uri=ref.ref)
        return PlayResult(session, ref)

    def pause(self) -> None:
        self._command("pause")

    def resume(self) -> None:
        self._command("play")  # documented: play without uri resumes

    def stop(self) -> None:
        with self._cond:
            self._current = None
        if self._transport is not None and self._status in ("playing", "buffering"):
            self._command("pause")  # Soloist has no stop command

    def set_volume(self, level: int) -> None:
        self._volume = max(0, min(100, level))
        if self._transport is not None:
            self._command("set_volume", volume=self._volume)

    def get_status(self) -> PlaybackStatus:
        if self._transport is None:
            return PlaybackStatus(self.name, PlayerState.UNAVAILABLE, detail="not connected")
        state = {
            "playing": PlayerState.PLAYING,
            "buffering": PlayerState.PLAYING,
            "paused": PlayerState.PAUSED,
        }.get(self._status, PlayerState.IDLE)
        current = self._current
        return PlaybackStatus(self.name, state, current.ref if current else None, volume=self._volume)

    # ----------------------------------------------------------------- events

    def _read_loop(self, transport: Transport) -> None:
        try:
            while self._transport is transport:
                message = transport.recv(timeout_s=1.0)
                if message is None:
                    continue
                self._handle(message)
        except ConnectionError:
            pass
        finally:
            if self._transport is transport:
                self._transport = None
                with self._cond:
                    self._logged_in = False
                    lost = self._current
                    self._current = None
                    self._cond.notify_all()
                if not self._closing:
                    log.warning("Soloist WebSocket closed")
                    self._backoff.failed(self._clock_ms())
                    if lost is not None and lost.started is not None and self._listener:
                        self._listener(TrackFailed(self.name, lost.session, "Soloist connection lost"))

    def _handle(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if kind in ("command_result", "error"):
            with self._cond:
                if self._awaiting is not None:
                    self._reply = message
                    self._cond.notify_all()
            return
        if kind == "auth_state":
            with self._cond:
                self._logged_in = bool(message.get("logged_in"))
                self._active_device = bool(message.get("is_active"))
                self._cond.notify_all()
            return
        if kind == "device_changed":
            self._active_device = bool(message.get("is_active"))
            return
        if kind == "volume_changed" and isinstance(message.get("volume"), int):
            self._volume = message["volume"]
            return
        if kind == "playback_state":
            self._on_item(_item_uri(message.get("item")))
            self._on_status(message.get("status"))
            return
        if kind == "track_changed":
            self._on_item(_item_uri(message.get("item")))
            return
        if kind == "playback_changed":
            self._on_status(message.get("status"))

    def _on_item(self, uri: str | None) -> None:
        with self._cond:
            exp = self._current
            if exp is None or uri is None:
                return
            if uri == exp.ref.ref:
                exp.started = exp.started or self._clock_ms()
                return
            if exp.started is None:
                return  # still the previous item; ours hasn't started yet
            self._current = None
        # Autoplay/continuation moved on to another track: controlled stop.
        self._finish(exp, "continued to another item")

    def _on_status(self, status: object) -> None:
        if isinstance(status, str):
            self._status = status
        if status != "idle":
            return
        with self._cond:
            exp = self._current
            if exp is None or exp.started is None:
                return
            self._current = None
        self._finish(exp, "player went idle")

    def _finish(self, exp: _Expectation, why: str) -> None:
        log.info("spotify single finished (%s)", why)
        threading.Thread(target=self._pause_quietly, name="soloist-stop", daemon=True).start()
        if self._listener is not None:
            self._listener(TrackEnded(self.name, exp.session))

    def _pause_quietly(self) -> None:
        try:
            if self._status in ("playing", "buffering"):
                self._command("pause")
        except PlaybackError as exc:
            log.warning("controlled stop failed: %s", exc)


@dataclass
class _Expectation:
    session: int
    ref: MediaRef
    started: int | None = None


def _item_uri(item: object) -> str | None:
    if isinstance(item, dict) and isinstance(item.get("uri"), str):
        return item["uri"]
    return None


# --------------------------------------------------------------------------- build lifecycle


@dataclass(frozen=True, slots=True)
class SoloistBuildInfo:
    installed: bool
    version_text: str = ""
    build_date: date | None = None
    expires: date | None = None
    days_left: int | None = None
    problem: str = ""

    @property
    def update_required(self) -> bool:
        return self.days_left is not None and self.days_left <= 0


_ISO_DATE = re.compile(r"(20\d{2})-(\d{2})-(\d{2})")
_EPOCH = re.compile(r"\b(1[6-9]\d{8})(\d{3})?\b")


def parse_build_date(version_text: str) -> date | None:
    """Best-effort: the ``--version`` format is not documented, so accept an ISO date
    or a Unix timestamp (seconds or milliseconds) and otherwise report unknown."""
    if m := _ISO_DATE.search(version_text):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    if m := _EPOCH.search(version_text):
        return datetime.fromtimestamp(int(m.group(1)), tz=UTC).date()
    return None


def soloist_build_info(cfg: SpotifyConfig, *, today: date | None = None) -> SoloistBuildInfo:
    binary = Path(cfg.binary_path)
    if not binary.is_file():
        return SoloistBuildInfo(False, problem=f"{binary} not found — download it from Spotify (docs/SPOTIFY.md)")
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, never includes the API key
            [str(binary), "--version"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return SoloistBuildInfo(True, problem=f"cannot run {binary} --version: {exc}")
    text = (proc.stdout + proc.stderr).strip()
    if proc.returncode == 10:
        return SoloistBuildInfo(True, text, problem="build expired (exit code 10): install a fresh build", days_left=0)
    built = parse_build_date(text)
    if built is None:
        return SoloistBuildInfo(True, text, problem="build date not recognised; check `soloist --version` manually")
    expires = built + timedelta(days=cfg.build_lifetime_days)
    days_left = (expires - (today or date.today())).days
    problem = ""
    if days_left <= 0:
        problem = "build expired: install a fresh Soloist build"
    elif days_left <= cfg.expiry_warning_days:
        problem = f"build expires in {days_left} days: plan an update"
    return SoloistBuildInfo(True, text, built, expires, days_left, problem)
