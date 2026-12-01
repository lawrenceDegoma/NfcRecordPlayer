"""End-to-end scenarios through the real engine, detector and state machine.

Each test names the CLAUDE.md §11 requirement it proves. Time is simulated: the rig
polls the fake NFC reader every 100 ms and pumps the engine in 10 ms ticks.
"""

from __future__ import annotations

import dataclasses

from record_console.config import Config, PathsConfig
from record_console.db import Repository
from record_console.models import Backend, Phase, SelectionStatus
from record_console.playback.base import BackendUnavailable, MediaUnavailable
from record_console.state_machine import LedPattern
from support import UNKNOWN_UID, configured_repo, make_config, sim_tag


# §11.3 ------------------------------------------------------------------------------
def test_three_stable_reads_trigger_exactly_one_play(rig):
    rig.reader.place(sim_tag(2))
    rig.advance(150)  # two reads so far
    assert rig.plays() == []
    rig.advance(100)  # third read
    assert rig.plays() == ["mj-beat-it.flac"]
    assert rig.status is SelectionStatus.PLAYING
    assert rig.indicator.current is LedPattern.PLAYING


# §11.4 ------------------------------------------------------------------------------
def test_same_record_for_an_hour_never_retriggers(rig):
    rig.place(2)
    rig.advance(60 * 60 * 1_000, tick=100)
    assert rig.plays() == ["mj-beat-it.flac"]
    assert rig.polls > 35_000
    assert rig.verbs() == ["start", "play"]


# §11.5 ------------------------------------------------------------------------------
def test_missed_reads_shorter_than_grace_do_not_stop_or_restart(rig):
    rig.place(2)
    for _ in range(20):  # twenty separate 500 ms dropouts
        rig.reader.dropouts = 5
        rig.advance(1_000)
    assert rig.verbs() == ["start", "play"]
    assert rig.status is SelectionStatus.PLAYING


# §11.6 ------------------------------------------------------------------------------
def test_removal_past_grace_stops_once_and_clears(rig):
    rig.place(2)
    rig.reader.remove()
    rig.advance(600)
    assert rig.status is SelectionStatus.PLAYING  # still within grace
    rig.advance(5_000)
    assert rig.verbs() == ["start", "play", "stop"]
    assert rig.state.selection is None and rig.state.phase is Phase.IDLE
    assert rig.indicator.current is LedPattern.READY


# §11.7 ------------------------------------------------------------------------------
def test_replacing_a_record_stops_previous_then_plays_new_exactly_once(rig):
    rig.place(2)
    rig.reader.remove()
    rig.advance(200)  # quick swap, faster than the removal grace
    rig.reader.place(sim_tag(7))
    rig.advance(2_000)
    assert rig.verbs() == ["start", "play", "stop", "play"]
    assert rig.plays() == ["mj-beat-it.flac", "styles-golden.flac"]
    assert rig.state.selection.record.slug == "styles-golden"


def test_slow_swap_also_switches_exactly_once(rig):
    rig.place(2)
    rig.remove(settle_ms=2_000)
    rig.place(7, settle_ms=2_000)
    assert rig.verbs() == ["start", "play", "stop", "play"]


# §11.8 ------------------------------------------------------------------------------
def test_unknown_tag_does_not_play(rig):
    rig.reader.place(UNKNOWN_UID)
    rig.advance(2_000)
    assert rig.plays() == []
    assert rig.status is SelectionStatus.UNKNOWN_TAG
    assert rig.indicator.current is LedPattern.ATTENTION
    rig.press()  # the knob does nothing for an unknown record
    assert rig.plays() == []


# §11.9 ------------------------------------------------------------------------------
def test_missing_file_or_absent_spotify_uri_never_crashes(make_rig, catalog_rows, tmp_path):
    media = tmp_path / "music"
    media.mkdir()
    (media / "present.flac").write_bytes(b"fLaC")
    repo = Repository.open(":memory:")
    repo.seed(catalog_rows)
    for n, slug in enumerate(["mj-you-rock-my-world", "mj-beat-it", "mj-smooth-criminal", "styles-golden"], 1):
        repo.assign_tag(slug, sim_tag(n))
    repo.set_media("mj-you-rock-my-world", local_file="present.flac")
    repo.set_media("mj-beat-it", local_file="missing.flac")
    repo.set_media("mj-smooth-criminal", preferred_backend=Backend.SPOTIFY)  # no URI
    repo.set_media("styles-golden", spotify_uri="spotify:track:" + "A" * 22, preferred_backend=Backend.SPOTIFY)
    config = dataclasses.replace(Config(), paths=PathsConfig(database=tmp_path / "x.db", media_root=media))
    rig = make_rig(config, repo, check_files=True)

    rig.place(2)
    assert rig.status is SelectionStatus.UNCONFIGURED and rig.state.selection.problem.value == "media_missing"
    rig.remove()
    rig.place(3)
    assert rig.status is SelectionStatus.UNCONFIGURED
    assert rig.state.selection.problem.value == "UNCONFIGURED_MEDIA"
    rig.remove()
    rig.place(4)  # Spotify is disabled in config: reported, not attempted
    assert rig.state.selection.problem.value == "backend_disabled"
    rig.remove()
    rig.place(1)  # and the console still works normally afterwards
    assert rig.plays() == ["present.flac"]
    assert rig.status is SelectionStatus.PLAYING


def test_media_deleted_after_resolution_is_handled_by_the_backend(rig):
    rig.backend.fail_next(MediaUnavailable("file not found: x.flac"))
    rig.place(2)
    assert rig.status is SelectionStatus.FAILED
    rig.advance(30_000)
    assert rig.verbs() == ["start", "play"]  # not retryable: no loop


# §11.10 -----------------------------------------------------------------------------
def test_short_and_long_press_are_disambiguated(rig):
    rig.place(2)
    rig.press(hold_ms=200)
    assert rig.status is SelectionStatus.PAUSED
    rig.press(hold_ms=2_500)  # long-ish, but under 3 s: still a short press
    assert rig.status is SelectionStatus.PLAYING
    assert LedPattern.HOLD in rig.indicator.history  # feedback was shown while held
    rig.controls.button(True)
    rig.advance(3_100)  # crosses the threshold while still held
    assert rig.engine.exit_reason == "poweroff"
    assert rig.state.phase is Phase.SHUTTING_DOWN
    rig.controls.button(False)
    rig.advance(200)
    assert rig.verbs().count("pause") == 1 and rig.verbs().count("resume") == 1  # no stray press


# §11.11 -----------------------------------------------------------------------------
def test_backend_outage_retries_with_backoff_then_waits_for_the_owner(rig):
    for _ in range(4):
        rig.backend.fail_next(BackendUnavailable("mpv not running"))
    rig.place(2)
    assert rig.status is SelectionStatus.FAILED
    assert rig.indicator.current is LedPattern.FAULT
    rig.advance(60_000)
    # 1 attempt + 3 retries (1 s, 3 s, 8 s) and then nothing — no busy loop.
    assert rig.plays() == ["mj-beat-it.flac"] * 4
    assert rig.status is SelectionStatus.FAILED
    rig.press()  # the owner retries intentionally; the backend is healthy again
    assert rig.status is SelectionStatus.PLAYING


def test_player_crash_mid_song_recovers_automatically(rig):
    rig.place(2)
    rig.backend.crash()
    rig.advance(100)
    assert rig.status is SelectionStatus.FAILED
    rig.advance(1_100)
    assert rig.status is SelectionStatus.PLAYING
    assert rig.plays() == ["mj-beat-it.flac", "mj-beat-it.flac"]


def test_reader_unplugged_keeps_music_and_reconnects_with_backoff(rig):
    rig.place(2)
    rig.reader.broken = True
    rig.advance(1_000)
    assert rig.indicator.current is LedPattern.FAULT
    assert rig.status is SelectionStatus.PLAYING  # music unaffected
    reads_before = rig.reader.reads
    rig.advance(60_000)
    # Backoff 0.5, 1, 2, 4, 8, 16, 30 … s: a handful of attempts per minute, not 600.
    assert rig.reader.reads - reads_before == 0
    assert rig.polls < 30
    rig.reader.broken = False
    rig.advance(31_000)
    assert rig.state.reader_ok
    assert rig.indicator.current is LedPattern.PLAYING
    assert rig.verbs() == ["start", "play"]  # same record still there: no restart


def test_record_removed_while_reader_was_unplugged_is_noticed_after_recovery(rig):
    rig.place(2)
    rig.reader.broken = True
    rig.advance(1_000)
    rig.reader.remove()
    rig.reader.broken = False
    rig.advance(35_000)
    assert rig.state.selection is None
    assert rig.verbs() == ["start", "play", "stop"]


# §11.12 -----------------------------------------------------------------------------
def test_track_end_stays_ended_and_button_replays_once(rig):
    rig.place(2)
    rig.backend.finish()
    rig.advance(10 * 60 * 1_000, tick=100)
    assert rig.status is SelectionStatus.ENDED
    assert rig.plays() == ["mj-beat-it.flac"]
    rig.press()
    assert rig.plays() == ["mj-beat-it.flac"] * 2
    assert rig.status is SelectionStatus.PLAYING


def test_remount_after_end_plays_again(rig):
    rig.place(2)
    rig.backend.finish()
    rig.advance(100)
    rig.remove()
    rig.place(2)
    assert rig.plays() == ["mj-beat-it.flac"] * 2


# §11.13 -----------------------------------------------------------------------------
def test_startup_with_a_record_already_mounted_plays_once(catalog_rows, clock):
    from support import Rig

    rig = Rig(make_config(), configured_repo(catalog_rows), clock)
    rig.reader.place(sim_tag(5))  # on the platter before power-on
    rig.boot()
    rig.advance(5_000)
    assert rig.plays() == ["mj-love-never-felt-so-good.flac"]
    rig.console.close()


# §11.14 -----------------------------------------------------------------------------
def test_shutdown_while_playing_releases_everything_and_flushes(catalog_rows, clock, tmp_path):
    from support import Rig

    db = tmp_path / "records.db"
    repo = Repository.open(db)
    repo.seed(catalog_rows)
    for r in repo.list_records():
        repo.assign_tag(r.slug, sim_tag(r.number))
        repo.set_media(r.slug, local_file=f"{r.slug}.flac")
    rig = Rig(make_config(), repo, clock).boot()
    rig.place(2)
    rig.turn(+3)  # volume 52, not yet saved (5 s throttle)
    rig.controls.button(True)
    rig.advance(3_100)
    assert rig.engine.exit_reason == "poweroff"
    rig.console.close()
    assert rig.verbs()[-2:] == ["stop", "close"]
    assert rig.backend.closed and not rig.reader.is_open
    assert rig.indicator.closed
    reopened = Repository.open(db)
    assert reopened.get_setting("volume") == "52"  # flushed on shutdown
    reopened.close()


def test_volume_is_persisted_once_the_knob_rests(rig):
    rig.turn(+1)
    rig.turn(+1)
    assert rig.repo.get_setting("volume") is None
    rig.advance(5_100)
    assert rig.repo.get_setting("volume") == "48"


def test_sigterm_stops_without_powering_off(rig):
    rig.place(2)
    rig.console.request_stop(reason="SIGTERM")
    rig.advance(10)
    assert rig.engine.exit_reason == "exit"
    assert rig.verbs()[-1] == "stop"


# Removal policy variants -----------------------------------------------------------
def test_pause_on_removal_mode_end_to_end(make_rig):
    from record_console.config import RemovalAction

    rig = make_rig(make_config(removal_action=RemovalAction.PAUSE))
    rig.place(2)
    rig.remove()
    assert rig.verbs() == ["start", "play", "pause"]
    assert rig.state.parked is not None
    rig.place(2)
    assert rig.status is SelectionStatus.PAUSED  # waits for the knob by default
    rig.press()
    assert rig.verbs() == ["start", "play", "pause", "resume"]
