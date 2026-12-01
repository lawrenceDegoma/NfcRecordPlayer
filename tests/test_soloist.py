"""Spotify Soloist backend against a mock WebSocket transport (documented protocol)."""

from __future__ import annotations

import queue
import threading
import time
from datetime import date

import pytest

from record_console.config import SpotifyConfig
from record_console.models import Backend, MediaRef
from record_console.playback.base import BackendUnavailable, MediaUnavailable, PlaybackError, TrackEnded
from record_console.playback.soloist import SoloistBackend, parse_build_date, soloist_build_info
from support import FakeClock

TRACK = "spotify:track:" + "4" * 22
NEXT = "spotify:track:" + "7" * 22


class MockSoloist:
    """Server side of the documented WebSocket API."""

    def __init__(self, *, logged_in: bool = True, reject: set[str] | None = None):
        self.inbox: list[dict] = []
        self._out: queue.Queue = queue.Queue()
        self.logged_in = logged_in
        self.reject = reject or set()
        self.closed = False
        self._out.put({"type": "auth_state", "logged_in": logged_in, "is_active": False, "device_name": "Console"})

    # Transport protocol (client side)
    def send(self, message: dict) -> None:
        if self.closed:
            raise ConnectionError("closed")
        self.inbox.append(message)
        command = message["command"]
        if command in self.reject:
            self._out.put({"type": "error", "message": f"{command} not allowed"})
        else:
            self._out.put({"type": "command_result", "command": command})
        if command == "play" and "uri" in message:
            self.push({"type": "track_changed", "item": {"uri": message["uri"], "entity_type": "track"}})
            self.push({"type": "playback_changed", "status": "playing"})

    def recv(self, timeout_s: float):
        if self.closed:
            raise ConnectionError("closed")
        try:
            return self._out.get(timeout=min(timeout_s, 0.05))
        except queue.Empty:
            return None

    def close(self) -> None:
        self.closed = True

    def push(self, event: dict) -> None:
        self._out.put(event)

    def commands(self) -> list[str]:
        return [m["command"] for m in self.inbox]


def make(server: MockSoloist, **cfg) -> tuple[SoloistBackend, list]:
    events: list = []
    backend = SoloistBackend(
        SpotifyConfig(enabled=True, command_timeout_ms=500, **cfg),
        transport_factory=lambda: server,
        clock_ms=FakeClock(),
    )
    backend.set_listener(events.append)
    return backend, events


def wait_for(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("timed out")


def test_play_disables_shuffle_and_repeat_before_playing_one_track():
    server = MockSoloist()
    backend, _ = make(server)
    result = backend.play_track(MediaRef(Backend.SPOTIFY, TRACK))
    assert result.session == 1
    assert server.commands() == ["activate", "set_shuffle", "set_repeat_track", "set_repeat_context", "play"]
    assert server.inbox[-1] == {"type": "command", "command": "play", "uri": TRACK}
    assert all(m["type"] == "command" for m in server.inbox)
    backend.close()


def test_continuation_to_another_track_is_stopped_and_reported_as_ended():
    server = MockSoloist()
    backend, events = make(server)
    backend.play_track(MediaRef(Backend.SPOTIFY, TRACK))
    wait_for(lambda: backend.get_status().state.value == "playing")
    server.push({"type": "track_changed", "item": {"uri": NEXT}})  # autoplay moved on
    wait_for(lambda: events)
    assert events == [TrackEnded("spotify", 1)]
    wait_for(lambda: server.commands()[-1] == "pause")  # controlled stop
    backend.close()


def test_idle_after_our_track_counts_as_ended():
    server = MockSoloist()
    backend, events = make(server)
    backend.play_track(MediaRef(Backend.SPOTIFY, TRACK))
    wait_for(lambda: backend.get_status().state.value == "playing")
    server.push({"type": "playback_changed", "status": "idle"})
    wait_for(lambda: events)
    assert events == [TrackEnded("spotify", 1)]
    backend.close()


def test_resume_uses_play_without_uri_and_stop_pauses():
    server = MockSoloist()
    backend, _ = make(server)
    backend.play_track(MediaRef(Backend.SPOTIFY, TRACK))
    wait_for(lambda: backend.get_status().state.value == "playing")
    backend.pause()
    backend.resume()
    assert server.inbox[-1] == {"type": "command", "command": "play"}
    backend.stop()
    assert server.commands()[-1] == "pause"
    backend.close()


def test_unpaired_soloist_is_unavailable_and_backs_off():
    server = MockSoloist(logged_in=False)
    backend, _ = make(server)
    with pytest.raises(BackendUnavailable, match="not paired"):
        backend.start()
    with pytest.raises(BackendUnavailable, match="backoff"):
        backend.start()


def test_rejected_command_raises_a_playback_error():
    server = MockSoloist(reject={"play"})
    backend, _ = make(server)
    with pytest.raises(PlaybackError, match="rejected"):
        backend.play_track(MediaRef(Backend.SPOTIFY, TRACK))
    backend.close()


def test_only_track_uris_are_accepted():
    backend, _ = make(MockSoloist())
    with pytest.raises(MediaUnavailable):
        backend.play_track(MediaRef(Backend.SPOTIFY, "spotify:album:" + "1" * 22))


def test_non_loopback_url_is_refused_even_if_constructed_directly():
    from record_console.playback.soloist import WebSocketTransport

    with pytest.raises(BackendUnavailable, match="non-loopback"):
        WebSocketTransport("ws://192.168.1.5:8765", 1.0)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("soloist 1.4.2 (build 2026-11-02T10:00:00Z) linux aarch64", date(2026, 11, 2)),
        ("Spotify Soloist v1.0 built 1793000000", date(2026, 10, 26)),
        ("no date here", None),
    ],
)
def test_build_date_parsing_is_best_effort(text, expected):
    assert parse_build_date(text) == expected


def test_build_info_reports_expiry(tmp_path):
    script = tmp_path / "soloist"
    script.write_text("#!/bin/sh\necho 'soloist 1.0 build 2026-10-01'\n")
    script.chmod(0o755)
    cfg = SpotifyConfig(binary_path=script, expiry_warning_days=21)
    info = soloist_build_info(cfg, today=date(2026, 12, 20))
    assert info.expires == date(2026, 12, 30) and info.days_left == 10
    assert "expires in 10 days" in info.problem
    expired = soloist_build_info(cfg, today=date(2027, 1, 5))
    assert expired.update_required


def test_missing_binary_is_reported(tmp_path):
    info = soloist_build_info(SpotifyConfig(binary_path=tmp_path / "nope"))
    assert not info.installed and "not found" in info.problem


def test_connection_loss_mid_track_reports_failure():
    server = MockSoloist()
    backend, events = make(server)
    backend.play_track(MediaRef(Backend.SPOTIFY, TRACK))
    wait_for(lambda: backend.get_status().state.value == "playing")
    server.close()
    wait_for(lambda: events)
    assert events[0].__class__.__name__ == "TrackFailed"
    assert threading.active_count() >= 1
