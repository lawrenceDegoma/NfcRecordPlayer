"""mpv backend: path safety, command line, IPC protocol, end-of-track and crash recovery."""

from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

from record_console.config import LocalPlaybackConfig
from record_console.models import Backend, MediaRef
from record_console.playback.base import BackendUnavailable, MediaUnavailable, TrackEnded, TrackFailed
from record_console.playback.local import LocalBackend, build_mpv_argv, resolve_media_path
from record_console.tones import write_chime
from support import FakeClock

# ------------------------------------------------------------------ fakes


class FakeProcess:
    pid = 4242

    def __init__(self) -> None:
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self) -> None:
        self.returncode = -15

    def kill(self) -> None:
        self.returncode = -9

    def wait(self, timeout=None):
        self.returncode = self.returncode if self.returncode is not None else 0
        return self.returncode


class FakeMpv:
    """Speaks just enough of mpv's JSON IPC protocol over a socketpair."""

    def __init__(self, sock: socket.socket, *, legacy: bool = False):
        self.sock = sock
        #: Older mpv (e.g. 0.35 on Raspberry Pi OS Bookworm) may not return the playlist
        #: entry id from loadfile; the backend must then bind via the start-file event.
        self.legacy = legacy
        self.commands: list[list] = []
        self.entry = 0
        self.idle = True
        self._buf = b""
        self._lock = threading.Lock()
        threading.Thread(target=self._serve, daemon=True).start()

    def send(self, message: dict) -> None:
        with self._lock:
            try:
                self.sock.sendall((json.dumps(message) + "\n").encode())
            except OSError:
                pass

    def _serve(self) -> None:
        while True:
            try:
                chunk = self.sock.recv(4096)
            except OSError:
                return
            if not chunk:
                return
            self._buf += chunk
            while b"\n" in self._buf:
                line, self._buf = self._buf.split(b"\n", 1)
                self._handle(json.loads(line))

    def _handle(self, msg: dict) -> None:
        cmd = msg["command"]
        self.commands.append(cmd)
        reply = {"request_id": msg["request_id"], "error": "success", "data": None}
        if cmd[0] == "loadfile":
            previous = self.entry
            self.entry += 1
            reply["data"] = None if self.legacy else {"playlist_entry_id": self.entry}
            self.send(reply)
            if previous and not self.idle:
                self.send({"event": "end-file", "reason": "stop", "playlist_entry_id": previous})
            self.idle = False
            self.send({"event": "start-file", "playlist_entry_id": self.entry})
            return
        if cmd[0] == "stop" and not self.idle:
            self.send(reply)
            self.idle = True
            self.send({"event": "end-file", "reason": "stop", "playlist_entry_id": self.entry})
            return
        if cmd == ["get_property", "idle-active"]:
            reply["data"] = self.idle
        elif cmd == ["get_property", "time-pos"]:
            reply["data"] = 12.5
        self.send(reply)

    def finish(self, reason: str = "eof", **extra) -> None:
        self.idle = True
        self.send({"event": "end-file", "reason": reason, "playlist_entry_id": self.entry, **extra})

    def die(self) -> None:
        self.sock.close()


class Harness:
    def __init__(self, tmp_path: Path, *, legacy_mpv: bool = False):
        self.legacy_mpv = legacy_mpv
        self.media = tmp_path / "music"
        self.media.mkdir()
        (self.media / "beat-it.flac").write_bytes(b"fLaC")
        (self.media / "golden.mp3").write_bytes(b"ID3")
        self.clock = FakeClock()
        self.spawned: list[list[str]] = []
        self.servers: list[FakeMpv] = []
        self.events: list = []
        self.cfg = LocalPlaybackConfig(mpv_path=sys.executable, audio_device="alsa/recordconsole")
        self.backend = LocalBackend(
            self.cfg,
            media_root=self.media,
            runtime_dir=tmp_path / "run",
            clock_ms=self.clock,
            connect=self._connect,
            spawn=self._spawn,
        )
        self.backend.set_listener(self.events.append)

    def _spawn(self, argv):
        self.spawned.append(argv)
        return FakeProcess()

    def _connect(self, path):
        ours, theirs = socket.socketpair()
        self.servers.append(FakeMpv(theirs, legacy=self.legacy_mpv))
        return ours

    @property
    def mpv(self) -> FakeMpv:
        return self.servers[-1]

    def wait_for(self, predicate, timeout: float = 2.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.005)
        raise AssertionError("condition not met in time")


@pytest.fixture
def h(tmp_path):
    harness = Harness(tmp_path)
    yield harness
    harness.backend.close()


def local(ref: str) -> MediaRef:
    return MediaRef(Backend.LOCAL, ref)


# ------------------------------------------------------------------ paths


def test_resolve_media_path_accepts_files_inside_the_root(h):
    assert resolve_media_path(h.media, "beat-it.flac") == (h.media / "beat-it.flac").resolve()


@pytest.mark.parametrize(
    "ref, reason",
    [
        ("missing.flac", "not found"),
        ("../outside.flac", "'..'"),
        ("/etc/passwd.mp3", "relative"),
        ("notes.txt", "audio file"),
    ],
)
def test_resolve_media_path_rejects_unsafe_or_missing(h, ref, reason):
    with pytest.raises(MediaUnavailable, match=reason):
        resolve_media_path(h.media, ref)


def test_symlink_escaping_the_media_root_is_rejected(h, tmp_path):
    secret = tmp_path / "secret.flac"
    secret.write_bytes(b"x")
    (h.media / "sneaky.flac").symlink_to(secret)
    with pytest.raises(MediaUnavailable, match="outside the media folder"):
        resolve_media_path(h.media, "sneaky.flac")


def test_directories_are_not_playable(h):
    (h.media / "album.flac").mkdir()
    with pytest.raises(MediaUnavailable, match="regular file"):
        resolve_media_path(h.media, "album.flac")


def test_missing_media_root_is_reported(tmp_path):
    with pytest.raises(MediaUnavailable, match="does not exist"):
        resolve_media_path(tmp_path / "nowhere", "a.flac")


# ------------------------------------------------------------------ command line


def test_mpv_argv_is_a_safe_single_track_player(tmp_path):
    argv = build_mpv_argv(LocalPlaybackConfig(audio_device="alsa/recordconsole"), tmp_path / "mpv.sock", 40)
    assert argv[0] == "mpv"
    for flag in (
        "--idle=yes",
        "--no-config",
        "--keep-open=no",
        "--loop-file=no",
        "--loop-playlist=no",
        "--load-scripts=no",
        "--ytdl=no",
        "--no-video",
        "--volume=40",
        "--audio-device=alsa/recordconsole",
    ):
        assert flag in argv
    assert not any(a.endswith((".mp3", ".flac")) for a in argv)  # never a file on the command line


def test_auto_audio_device_is_omitted(tmp_path):
    argv = build_mpv_argv(LocalPlaybackConfig(), tmp_path / "s", 10)
    assert not any(a.startswith("--audio-device") for a in argv)


# ------------------------------------------------------------------ IPC behaviour


def test_play_unpauses_then_loads_one_file_with_replace(h):
    result = h.backend.play_track(local("beat-it.flac"))
    assert result.session == 1
    assert h.mpv.commands[-2] == ["set_property", "pause", False]
    assert h.mpv.commands[-1] == ["loadfile", str((h.media / "beat-it.flac").resolve()), "replace"]
    assert len(h.spawned) == 1


def test_missing_file_never_reaches_mpv(h):
    with pytest.raises(MediaUnavailable):
        h.backend.play_track(local("nope.flac"))
    assert h.spawned == []  # rejected before mpv was even started


def test_natural_end_reports_track_ended_for_that_session(h):
    h.backend.play_track(local("beat-it.flac"))
    h.mpv.finish("eof")
    h.wait_for(lambda: h.events)
    assert h.events == [TrackEnded("local", 1)]


def test_replacing_a_track_does_not_report_the_old_one_as_ended(h):
    h.backend.play_track(local("beat-it.flac"))
    h.backend.play_track(local("golden.mp3"))  # mpv emits end-file reason=stop for entry 1
    time.sleep(0.05)
    assert h.events == []
    h.mpv.finish("eof")
    h.wait_for(lambda: h.events)
    assert h.events == [TrackEnded("local", 2)]


def test_stop_suppresses_end_events(h):
    h.backend.play_track(local("beat-it.flac"))
    h.backend.stop()
    time.sleep(0.05)
    assert h.events == []


def test_decode_error_is_reported_as_non_retryable(h):
    h.backend.play_track(local("beat-it.flac"))
    h.mpv.finish("error", file_error="unrecognized file format")
    h.wait_for(lambda: h.events)
    (event,) = h.events
    assert isinstance(event, TrackFailed) and not event.retryable


def test_pause_resume_volume_and_status(h):
    h.backend.play_track(local("beat-it.flac"))
    h.backend.pause()
    h.backend.set_volume(55)
    status = h.backend.get_status()
    assert status.state.value == "paused" and status.volume == 55 and status.position_s == 12.5
    h.backend.resume()
    assert ["set_property", "pause", True] in h.mpv.commands
    assert ["set_property", "volume", 55] in h.mpv.commands


def test_mpv_crash_reports_failure_and_restarts_with_backoff_not_a_busy_loop(h):
    h.backend.play_track(local("beat-it.flac"))
    h.mpv.die()
    h.wait_for(lambda: h.events)
    (event,) = h.events
    assert isinstance(event, TrackFailed) and event.retryable
    # Immediately afterwards: refuse fast, without spawning anything.
    with pytest.raises(BackendUnavailable, match="backoff"):
        h.backend.play_track(local("beat-it.flac"))
    assert len(h.spawned) == 1
    # After the backoff window a fresh mpv is spawned and playback works.
    h.clock.advance(1_000)
    h.backend.play_track(local("golden.mp3"))
    assert len(h.spawned) == 2


def test_older_mpv_without_entry_ids_in_replies_still_maps_end_of_track(tmp_path):
    h = Harness(tmp_path, legacy_mpv=True)
    try:
        h.backend.play_track(local("beat-it.flac"))
        h.backend.play_track(local("golden.mp3"))  # entry 1 ends with reason=stop
        time.sleep(0.05)
        assert h.events == []
        h.mpv.finish("eof")
        h.wait_for(lambda: h.events)
        assert h.events == [TrackEnded("local", 2)]
    finally:
        h.backend.close()


def test_close_quits_mpv(h):
    h.backend.play_track(local("beat-it.flac"))
    server = h.mpv
    h.backend.close()
    assert ["quit"] in server.commands


# ------------------------------------------------------------------ real mpv (optional)


needs_mpv = pytest.mark.skipif(shutil.which("mpv") is None, reason="mpv not installed")


class RealMpv:
    """A LocalBackend driving the real mpv binary with a silent audio output."""

    def __init__(self, tmp_path: Path):
        self.media = tmp_path / "m"
        write_chime(self.media / "short.wav", "both", duration_s=0.6)
        write_chime(self.media / "long.wav", "both", duration_s=6.0)
        (self.media / "corrupt.mp3").write_bytes(b"this is not audio" * 64)
        # Unix socket paths are limited to ~104 bytes on macOS: keep this one short.
        self.runtime = Path("/tmp") / f"rc-{os.getpid()}-{id(self) % 10_000}"
        self.events: list = []
        self.backend = LocalBackend(
            LocalPlaybackConfig(extra_args=("--ao=null",)), media_root=self.media, runtime_dir=self.runtime
        )
        self.backend.set_listener(self.events.append)

    def prop(self, name: str):
        return self.backend._ensure_running().get_property(name)

    def wait_for(self, predicate, timeout: float = 10.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.02)
        raise AssertionError(f"condition not met within {timeout}s; events={self.events}")

    def close(self) -> None:
        self.backend.close()
        shutil.rmtree(self.runtime, ignore_errors=True)


@pytest.fixture
def real(tmp_path):
    rig = RealMpv(tmp_path)
    yield rig
    rig.close()


@pytest.mark.integration
@needs_mpv
def test_real_mpv_accepts_our_command_line_and_plays_to_the_end(real):
    real.backend.start()  # every flag in build_mpv_argv must be valid, or mpv exits here
    assert real.backend.running
    real.backend.play_track(local("short.wav"))
    real.wait_for(lambda: real.events)
    assert real.events == [TrackEnded("local", 1)]
    time.sleep(0.3)
    assert real.events == [TrackEnded("local", 1)]  # exactly once, no auto-advance
    assert real.backend.get_status().state.value == "idle"


@pytest.mark.integration
@needs_mpv
def test_real_mpv_replacing_a_track_only_ends_the_new_one(real):
    real.backend.play_track(local("long.wav"))
    real.wait_for(lambda: real.prop("time-pos") not in (None, 0))
    real.backend.play_track(local("short.wav"))
    real.wait_for(lambda: real.events)
    assert real.events == [TrackEnded("local", 2)]  # the replaced long track never "ended"


@pytest.mark.integration
@needs_mpv
def test_real_mpv_pause_resume_volume_and_stop(real):
    real.backend.play_track(local("long.wav"))
    real.wait_for(lambda: (real.prop("time-pos") or 0) > 0.2)
    real.backend.pause()
    assert real.prop("pause") is True
    frozen = real.prop("time-pos")
    time.sleep(0.4)
    assert real.prop("time-pos") == pytest.approx(frozen, abs=0.05)  # really paused
    assert real.backend.get_status().state.value == "paused"
    real.backend.resume()
    real.wait_for(lambda: real.prop("time-pos") > frozen + 0.1)
    real.backend.set_volume(30)
    assert real.prop("volume") == pytest.approx(30)
    real.backend.stop()
    real.wait_for(lambda: real.prop("idle-active") is True)
    time.sleep(0.3)
    assert real.events == []  # stopping on purpose is not "the song ended"


@pytest.mark.integration
@needs_mpv
def test_real_mpv_reports_an_undecodable_file_as_non_retryable(real):
    real.backend.play_track(local("corrupt.mp3"))
    real.wait_for(lambda: real.events)
    (event,) = real.events
    assert isinstance(event, TrackFailed) and not event.retryable


@pytest.mark.integration
@needs_mpv
def test_real_mpv_killed_mid_song_is_reported_and_restarted(real):
    real.backend.play_track(local("long.wav"))
    real.wait_for(lambda: (real.prop("time-pos") or 0) > 0.1)
    real.backend._proc.kill()  # simulate mpv crashing
    real.wait_for(lambda: real.events)
    (event,) = real.events
    assert isinstance(event, TrackFailed) and event.retryable
    time.sleep(1.1)  # past the first backoff step
    real.backend.play_track(local("short.wav"))
    real.wait_for(lambda: len(real.events) == 2)
    assert real.events[1] == TrackEnded("local", 2)


@pytest.mark.integration
@needs_mpv
def test_real_mpv_rapid_swaps_never_leak_an_end_of_track(real):
    # A child swapping records as fast as they can: ten loads in quick succession.
    for i in range(10):
        real.backend.play_track(local("long.wav" if i % 2 else "short.wav"))
        time.sleep(0.03)
    real.backend.play_track(local("short.wav"))  # session 11 is the one left playing
    real.wait_for(lambda: real.events)
    time.sleep(0.5)
    assert real.events == [TrackEnded("local", 11)]
