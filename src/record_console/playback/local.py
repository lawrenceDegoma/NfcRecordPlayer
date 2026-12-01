"""Local file playback through one long-lived ``mpv`` process and its JSON IPC socket.

Why a persistent process: starting mpv per track costs noticeable latency on a Pi Zero
2 W, while an idle mpv answers ``loadfile`` almost instantly and gives us pause,
resume, volume and end-of-file events over a single local socket.

Safety rules (CLAUDE.md §4/§7):
* mpv is launched with an argument vector — never through a shell.
* File names travel inside JSON strings over IPC, never through a command line.
* Every path is resolved (symlinks included) and must stay inside the media root.
* ``loadfile … replace`` with ``--keep-open=no`` and no playlist: one file, then idle.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..catalog import validate_local_file
from ..config import LocalPlaybackConfig
from ..models import Backend, MediaRef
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

SOCKET_NAME = "mpv.sock"
STARTUP_TIMEOUT_S = 8.0


# --------------------------------------------------------------------------- paths


def resolve_media_path(media_root: Path, relative: str) -> Path:
    """Map a catalog ``local_file`` to a real, readable file inside ``media_root``.

    Raises :class:`MediaUnavailable` with an owner-friendly reason otherwise.
    """
    try:
        rel = validate_local_file(relative)
    except ValueError as exc:
        raise MediaUnavailable(str(exc)) from None
    try:
        root = media_root.resolve(strict=True)
    except OSError:
        raise MediaUnavailable(f"media folder {media_root} does not exist") from None
    try:
        path = (root / rel).resolve(strict=True)
    except OSError:
        raise MediaUnavailable(f"file not found: {rel}") from None
    if not path.is_relative_to(root):
        raise MediaUnavailable(f"{rel} points outside the media folder")
    if not path.is_file():
        raise MediaUnavailable(f"{rel} is not a regular file")
    if not os.access(path, os.R_OK):
        raise MediaUnavailable(f"{rel} is not readable by this user")
    return path


# --------------------------------------------------------------------------- IPC client


class MpvCommandError(PlaybackError):
    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.code = code


#: mpv's answer while a property has no value yet (e.g. ``time-pos`` before the file
#: has finished loading). That's a normal transient, not a failure.
PROPERTY_UNAVAILABLE = "property unavailable"


class MpvIpc:
    """Minimal mpv JSON IPC client over an already-connected stream socket.

    Replies are matched by ``request_id``; everything else is an event handed to
    ``on_event`` from the reader thread. ``on_close`` fires once when the socket dies.
    """

    def __init__(
        self,
        sock: socket.socket,
        *,
        on_event: Callable[[dict[str, Any]], None],
        on_close: Callable[[], None],
        timeout_s: float = 2.0,
    ):
        self._sock = sock
        self._on_event = on_event
        self._on_close = on_close
        self._timeout_s = timeout_s
        self._lock = threading.Lock()
        self._pending: dict[int, list[Any]] = {}
        self._next_id = 1
        self._closed = False
        self._send_lock = threading.Lock()
        self._reader = threading.Thread(target=self._read_loop, name="mpv-ipc", daemon=True)
        self._reader.start()

    @property
    def closed(self) -> bool:
        return self._closed

    def command(self, *args: Any) -> Any:
        if self._closed:
            raise BackendUnavailable("mpv IPC connection is closed")
        done = threading.Event()
        with self._lock:
            request_id = self._next_id
            self._next_id += 1
            slot: list[Any] = [done, None]
            self._pending[request_id] = slot
        payload = json.dumps({"command": list(args), "request_id": request_id}) + "\n"
        try:
            with self._send_lock:
                self._sock.sendall(payload.encode("utf-8"))
        except OSError as exc:
            self._pending.pop(request_id, None)
            raise BackendUnavailable(f"mpv IPC send failed: {exc}") from None
        if not done.wait(self._timeout_s):
            with self._lock:
                self._pending.pop(request_id, None)
            raise CommandTimeout(f"mpv did not answer {args[0]!r} within {self._timeout_s:.1f}s")
        reply = slot[1]
        if reply is None:
            raise BackendUnavailable("mpv IPC connection closed while waiting for a reply")
        if reply.get("error") != "success":
            raise MpvCommandError(f"mpv {args[0]!r} failed: {reply.get('error')}", reply.get("error"))
        return reply.get("data")

    def get_property(self, name: str) -> Any:
        """Read a property; ``None`` while mpv reports it as not available yet."""
        try:
            return self.command("get_property", name)
        except MpvCommandError as exc:
            if exc.code == PROPERTY_UNAVAILABLE:
                return None
            raise

    def close(self) -> None:
        self._shutdown()
        try:
            self._sock.close()
        except OSError:
            pass

    def _read_loop(self) -> None:
        buffer = b""
        try:
            while True:
                chunk = self._sock.recv(65536)
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if line.strip():
                        self._dispatch(line)
        except OSError:
            pass
        finally:
            self._shutdown()

    def _dispatch(self, line: bytes) -> None:
        try:
            message = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            log.debug("ignoring malformed mpv IPC line")
            return
        if not isinstance(message, dict):
            return
        request_id = message.get("request_id")
        if "event" not in message and isinstance(request_id, int):
            with self._lock:
                slot = self._pending.pop(request_id, None)
            if slot is not None:
                slot[1] = message
                slot[0].set()
            return
        if "event" in message:
            try:
                self._on_event(message)
            except Exception:  # pragma: no cover - listener bugs must not kill IPC
                log.exception("mpv event handler failed")

    def _shutdown(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            pending = list(self._pending.values())
            self._pending.clear()
        for slot in pending:
            slot[0].set()
        try:
            self._on_close()
        except Exception:  # pragma: no cover
            log.exception("mpv close handler failed")


# --------------------------------------------------------------------------- backend


def build_mpv_argv(cfg: LocalPlaybackConfig, socket_path: Path, volume: int) -> list[str]:
    """The exact mpv command line. Pure, so it can be inspected in tests."""
    argv = [
        cfg.mpv_path,
        "--idle=yes",
        "--no-config",
        "--no-terminal",
        "--no-video",
        "--audio-display=no",
        "--load-scripts=no",
        "--ytdl=no",
        "--input-default-bindings=no",
        "--keep-open=no",
        "--loop-file=no",
        "--loop-playlist=no",
        "--gapless-audio=no",
        "--resume-playback=no",
        "--save-position-on-quit=no",
        # Keep the audio device fed while paused: avoids I²S amplifier pops.
        "--audio-stream-silence=yes",
        "--volume-max=100",
        f"--volume={max(0, min(100, volume))}",
        f"--input-ipc-server={socket_path}",
    ]
    if cfg.audio_device != "auto":
        argv.append(f"--audio-device={cfg.audio_device}")
    argv.extend(cfg.extra_args)
    return argv


class LocalBackend:
    """Plays files from ``media_root`` through a supervised mpv process."""

    name = "local"

    def __init__(
        self,
        cfg: LocalPlaybackConfig,
        *,
        media_root: Path,
        runtime_dir: Path,
        initial_volume: int = 40,
        clock_ms: Callable[[], int] = lambda: time.monotonic_ns() // 1_000_000,
        connect: Callable[[Path], socket.socket] | None = None,
        spawn: Callable[[list[str]], subprocess.Popen] | None = None,
    ):
        self._cfg = cfg
        self._media_root = media_root
        self._socket_path = runtime_dir / SOCKET_NAME
        self._volume = initial_volume
        self._clock_ms = clock_ms
        self._connect = connect or _connect_unix
        self._spawn = spawn or _spawn_detached
        self._backoff = Backoff(1_000, cfg.restart_backoff_max_ms)
        self._listener: Listener | None = None
        self._proc: subprocess.Popen | None = None
        self._ipc: MpvIpc | None = None
        self._lock = threading.Lock()
        self._session = 0
        self._entry_to_session: dict[int, int] = {}
        self._orphan_ends: dict[int, dict[str, Any]] = {}
        self._active_session: int | None = None
        self._ref: MediaRef | None = None
        self._paused = False
        self._closing = False

    # ----------------------------------------------------------------- lifecycle

    def set_listener(self, listener: Listener) -> None:
        self._listener = listener

    def start(self) -> None:
        self._ensure_running()

    def close(self) -> None:
        self._closing = True
        ipc, proc = self._ipc, self._proc
        self._ipc = None
        self._proc = None
        if ipc is not None:
            try:
                ipc.command("quit")
            except PlaybackError:
                pass
            ipc.close()
        if proc is not None:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        _unlink_quietly(self._socket_path)

    @property
    def running(self) -> bool:
        return self._ipc is not None and not self._ipc.closed

    def _ensure_running(self) -> MpvIpc:
        if self._ipc is not None and not self._ipc.closed:
            return self._ipc
        now = self._clock_ms()
        wait = self._backoff.wait_ms(now)
        if wait:
            raise BackendUnavailable(f"mpv restart backoff: next attempt in {wait / 1000:.1f}s")
        try:
            self._ipc = self._launch()
        except BackendUnavailable:
            delay = self._backoff.failed(self._clock_ms())
            log.warning("mpv unavailable; retrying in %.1fs", delay / 1000)
            raise
        self._backoff.succeeded()
        return self._ipc

    def _launch(self) -> MpvIpc:
        self._terminate_process()
        if shutil.which(self._cfg.mpv_path) is None and not Path(self._cfg.mpv_path).is_file():
            raise BackendUnavailable(f"mpv not found ({self._cfg.mpv_path!r}); install it with apt")
        try:
            self._socket_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BackendUnavailable(f"cannot create {self._socket_path.parent}: {exc}") from None
        _unlink_quietly(self._socket_path)
        argv = build_mpv_argv(self._cfg, self._socket_path, self._volume)
        try:
            self._proc = self._spawn(argv)
        except OSError as exc:
            raise BackendUnavailable(f"cannot start mpv: {exc}") from None
        deadline = time.monotonic() + STARTUP_TIMEOUT_S
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise BackendUnavailable(f"mpv exited during startup (code {self._proc.returncode})")
            try:
                sock = self._connect(self._socket_path)
                break
            except OSError as exc:
                last_error = exc
                time.sleep(0.05)
        else:
            self._terminate_process()
            raise BackendUnavailable(f"mpv IPC socket did not appear: {last_error}")
        ipc = MpvIpc(
            sock,
            on_event=self._on_event,
            on_close=self._on_ipc_closed,
            timeout_s=self._cfg.ipc_timeout_ms / 1000,
        )
        log.info("mpv started", extra={"fields": {"pid": self._proc.pid}})
        return ipc

    def _terminate_process(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()

    # ----------------------------------------------------------------- commands

    def play_track(self, ref: MediaRef, *, from_start: bool = True) -> PlayResult:
        if ref.backend is not Backend.LOCAL:
            raise MediaUnavailable(f"local backend cannot play {ref.backend} media")
        path = resolve_media_path(self._media_root, ref.ref)
        ipc = self._ensure_running()
        with self._lock:
            self._session += 1
            session = self._session
            self._active_session = session
        # Unpause first so the new file never starts silently paused.
        ipc.command("set_property", "pause", False)
        data = ipc.command("loadfile", str(path), "replace")
        entry = data.get("playlist_entry_id") if isinstance(data, dict) else None
        if isinstance(entry, int):
            self._bind_entry(entry, session)
        self._ref = ref
        self._paused = False
        return PlayResult(session, ref)

    def pause(self) -> None:
        if self.running:
            self._ensure_running().command("set_property", "pause", True)
            self._paused = True

    def resume(self) -> None:
        if self.running:
            self._ensure_running().command("set_property", "pause", False)
            self._paused = False

    def stop(self) -> None:
        with self._lock:
            self._active_session = None
        self._ref = None
        if self.running:
            self._ensure_running().command("stop")

    def set_volume(self, level: int) -> None:
        self._volume = max(0, min(100, level))
        if self.running:
            self._ensure_running().command("set_property", "volume", self._volume)

    def get_status(self) -> PlaybackStatus:
        if not self.running:
            wait = self._backoff.wait_ms(self._clock_ms())
            detail = f"restart in {wait / 1000:.0f}s" if wait else "not started"
            return PlaybackStatus(self.name, PlayerState.UNAVAILABLE, detail=detail)
        ipc = self._ensure_running()
        try:
            idle = ipc.get_property("idle-active")
            position = None if idle else ipc.get_property("time-pos")
        except PlaybackError as exc:
            return PlaybackStatus(self.name, PlayerState.UNAVAILABLE, detail=str(exc))
        if idle:
            state = PlayerState.IDLE
        else:
            state = PlayerState.PAUSED if self._paused else PlayerState.PLAYING
        return PlaybackStatus(self.name, state, None if idle else self._ref, position_s=position, volume=self._volume)

    # ----------------------------------------------------------------- events

    def _bind_entry(self, entry: int, session: int) -> None:
        with self._lock:
            self._entry_to_session[entry] = session
            orphan = self._orphan_ends.pop(entry, None)
        if orphan is not None:
            self._on_event(orphan)

    def _on_event(self, message: dict[str, Any]) -> None:
        event = message.get("event")
        entry = message.get("playlist_entry_id")
        if event == "start-file" and isinstance(entry, int):
            with self._lock:
                # Older mpv versions don't return the entry id from loadfile.
                if entry not in self._entry_to_session and self._active_session is not None:
                    self._entry_to_session[entry] = self._active_session
            return
        if event != "end-file" or not isinstance(entry, int):
            return
        with self._lock:
            session = self._entry_to_session.pop(entry, None)
            if session is None:
                self._orphan_ends[entry] = message
                if len(self._orphan_ends) > 16:  # bounded: drop the oldest
                    self._orphan_ends.pop(next(iter(self._orphan_ends)))
                return
            current = session == self._active_session
        reason = message.get("reason")
        if not current or self._listener is None:
            return  # replaced or stopped on purpose ("stop"/"redirect")
        if reason == "eof":
            self._listener(TrackEnded(self.name, session))
        elif reason == "error":
            detail = message.get("file_error") or "decode error"
            self._listener(TrackFailed(self.name, session, f"mpv could not play the file ({detail})", retryable=False))

    def _on_ipc_closed(self) -> None:
        if self._closing:
            return
        with self._lock:
            session = self._active_session
            self._active_session = None
        log.warning("mpv IPC connection lost")
        self._backoff.failed(self._clock_ms())
        if session is not None and self._listener is not None:
            self._listener(TrackFailed(self.name, session, "mpv stopped unexpectedly"))


# --------------------------------------------------------------------------- helpers


def _connect_unix(path: Path) -> socket.socket:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.connect(str(path))
    except OSError:
        sock.close()
        raise
    return sock


def _spawn_detached(argv: list[str]) -> subprocess.Popen:
    return subprocess.Popen(  # noqa: S603 - argument vector, no shell
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        start_new_session=True,
    )


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        log.debug("could not remove %s", path, exc_info=True)
