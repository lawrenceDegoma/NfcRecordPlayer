"""Pure transition tests: (state, event) -> (state', actions)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from record_console.config import RemovalAction, ResumePolicy
from record_console.models import (
    Backend,
    Booted,
    ConsoleState,
    HoldFeedback,
    LongPress,
    MediaRef,
    Phase,
    PlaybackEnded,
    PlaybackFailed,
    ReaderFault,
    ReaderRecovered,
    Record,
    RecordRemoved,
    RetryPlayback,
    SelectionStatus,
    ShortPress,
    ShutdownRequested,
    TagPlaced,
    TagProblem,
    TonearmMoved,
    VolumeTurned,
)
from record_console.state_machine import (
    ExitService,
    LedPattern,
    Log,
    PausePlayback,
    PlayTrack,
    Policy,
    PowerOff,
    ResumePlayback,
    ScheduleRetry,
    SetVolume,
    StateMachine,
    StopPlayback,
    led_pattern_for,
)

A, B, X = "04AAAAAAAAAAAA", "04BBBBBBBBBBBB", "04CCCCCCCCCCCC"


def record(n: int) -> Record:
    return Record(id=n, number=n, slug=f"song-{n}", artist="Artist", title=f"Song {n}", local_file=f"{n}.flac")


def placed(uid: str, n: int = 1, problem: TagProblem | None = None) -> TagPlaced:
    rec = record(n)
    media = None if problem else MediaRef(Backend.LOCAL, f"{n}.flac")
    return TagPlaced(uid, rec, media, problem)


def effects(actions) -> list:
    """Actions without log notes, for concise assertions."""
    return [a for a in actions if not isinstance(a, Log)]


@pytest.fixture
def sm() -> StateMachine:
    return StateMachine(Policy())


def ready(sm: StateMachine, volume: int = 40) -> ConsoleState:
    return sm.transition(sm.initial_state(volume), Booted()).state


def playing(sm: StateMachine, uid: str = A, n: int = 1) -> ConsoleState:
    return sm.transition(ready(sm), placed(uid, n)).state


def test_boot_applies_saved_volume_and_becomes_ready(sm):
    t = sm.transition(sm.initial_state(52), Booted())
    assert t.state.phase is Phase.IDLE
    assert effects(t.actions) == [SetVolume(52)]
    assert led_pattern_for(t.state) is LedPattern.READY


def test_place_plays_once_from_start(sm):
    t = sm.transition(ready(sm), placed(A))
    assert effects(t.actions) == [PlayTrack(1, MediaRef(Backend.LOCAL, "1.flac"), "01 · Artist — Song 1")]
    assert t.state.selection.status is SelectionStatus.PLAYING
    assert led_pattern_for(t.state) is LedPattern.PLAYING


def test_same_tag_again_never_restarts(sm):
    state = playing(sm)
    t = sm.transition(state, placed(A))
    assert t.actions == () and t.state == state


def test_swap_stops_previous_then_plays_new(sm):
    t = sm.transition(playing(sm), placed(B, 2))
    kinds = [type(a) for a in effects(t.actions)]
    assert kinds == [StopPlayback, PlayTrack]
    assert t.state.selection.uid == B and t.state.selection.play_id == 2


def test_removal_stops_and_clears(sm):
    t = sm.transition(playing(sm), RecordRemoved(A))
    assert effects(t.actions) == [StopPlayback()]
    assert t.state.selection is None and t.state.phase is Phase.IDLE


def test_removal_of_a_different_uid_is_ignored(sm):
    state = playing(sm)
    assert sm.transition(state, RecordRemoved(B)).state == state


@pytest.mark.parametrize("problem", list(TagProblem))
def test_problem_tags_never_play(sm, problem):
    t = sm.transition(ready(sm), placed(X, 3, problem))
    assert not any(isinstance(a, PlayTrack) for a in t.actions)
    assert led_pattern_for(t.state) is LedPattern.ATTENTION


def test_unknown_tag_replacing_a_playing_record_stops_it(sm):
    t = sm.transition(playing(sm), TagPlaced(X, None, None, TagProblem.UNKNOWN_TAG))
    assert effects(t.actions) == [StopPlayback()]
    assert t.state.selection.status is SelectionStatus.UNKNOWN_TAG


def test_short_press_toggles_pause_and_resume(sm):
    t1 = sm.transition(playing(sm), ShortPress())
    assert effects(t1.actions) == [PausePlayback()]
    assert led_pattern_for(t1.state) is LedPattern.PAUSED
    t2 = sm.transition(t1.state, ShortPress())
    assert effects(t2.actions) == [ResumePlayback()]
    assert t2.state.selection.status is SelectionStatus.PLAYING


def test_short_press_without_record_does_nothing(sm):
    state = ready(sm)
    t = sm.transition(state, ShortPress())
    assert effects(t.actions) == [] and t.state == state


def test_short_press_on_unknown_record_does_nothing(sm):
    state = sm.transition(ready(sm), placed(X, 3, TagProblem.UNKNOWN_TAG)).state
    assert effects(sm.transition(state, ShortPress()).actions) == []


def test_track_end_stays_selected_and_button_restarts_once(sm):
    state = playing(sm)
    ended = sm.transition(state, PlaybackEnded(1))
    assert ended.state.selection.status is SelectionStatus.ENDED
    assert effects(ended.actions) == []
    assert led_pattern_for(ended.state) is LedPattern.READY
    again = sm.transition(ended.state, ShortPress())
    assert [type(a) for a in effects(again.actions)] == [PlayTrack]
    assert again.state.selection.play_id == 2


def test_stale_end_of_track_is_ignored(sm):
    state = sm.transition(playing(sm), placed(B, 2)).state  # play_id 2 now
    assert sm.transition(state, PlaybackEnded(1)).state == state


def test_volume_steps_and_bounds(sm):
    state = ready(sm, volume=80)
    t = sm.transition(state, VolumeTurned(+1))
    assert effects(t.actions) == [SetVolume(84)]
    t = sm.transition(t.state, VolumeTurned(+5))
    assert t.state.volume == 85  # configured ceiling
    assert sm.transition(t.state, VolumeTurned(+1)).actions == ()  # already at max
    t = sm.transition(t.state, VolumeTurned(-100))
    assert t.state.volume == 0


def test_long_press_shuts_down_once_and_then_ignores_everything(sm):
    t = sm.transition(playing(sm), LongPress())
    assert effects(t.actions) == [StopPlayback(), PowerOff()]
    assert t.state.phase is Phase.SHUTTING_DOWN
    assert led_pattern_for(t.state) is LedPattern.SHUTDOWN
    for event in (LongPress(), ShortPress(), placed(B, 2), VolumeTurned(1)):
        assert sm.transition(t.state, event).actions == ()


def test_sigterm_exits_without_poweroff(sm):
    t = sm.transition(playing(sm), ShutdownRequested(poweroff=False, reason="SIGTERM"))
    assert effects(t.actions) == [StopPlayback(), ExitService()]


def test_hold_feedback_is_an_led_overlay(sm):
    state = playing(sm)
    held = sm.transition(state, HoldFeedback(True)).state
    assert led_pattern_for(held) is LedPattern.HOLD
    assert led_pattern_for(sm.transition(held, HoldFeedback(False)).state) is LedPattern.PLAYING


def test_reader_fault_keeps_music_and_shows_fault(sm):
    t = sm.transition(playing(sm), ReaderFault("spi"))
    assert effects(t.actions) == []
    assert t.state.selection.status is SelectionStatus.PLAYING
    assert led_pattern_for(t.state) is LedPattern.FAULT
    assert led_pattern_for(sm.transition(t.state, ReaderRecovered()).state) is LedPattern.PLAYING


def test_retryable_failure_schedules_bounded_retries(sm):
    state = playing(sm)
    play_id = state.selection.play_id
    delays = []
    for attempt in range(1, 5):
        t = sm.transition(state, PlaybackFailed(play_id, "mpv down", retryable=True))
        retry = [a for a in t.actions if isinstance(a, ScheduleRetry)]
        if attempt <= 3:
            assert len(retry) == 1
            delays.append(retry[0].delay_ms)
            state = sm.transition(t.state, RetryPlayback(play_id)).state
            play_id = state.selection.play_id
        else:
            assert retry == []  # gave up: no busy loop
            assert t.state.selection.status is SelectionStatus.FAILED
            assert led_pattern_for(t.state) is LedPattern.FAULT
    assert delays == [1_000, 3_000, 8_000]
    # A press is an intentional retry.
    again = sm.transition(t.state, ShortPress())
    assert [type(a) for a in effects(again.actions)] == [PlayTrack]


def test_non_retryable_failure_waits_for_the_owner(sm):
    state = playing(sm)
    t = sm.transition(state, PlaybackFailed(1, "corrupt file", retryable=False))
    assert effects(t.actions) == []
    assert t.state.selection.status is SelectionStatus.FAILED


def test_failure_while_paused_does_not_auto_restart(sm):
    paused = sm.transition(playing(sm), ShortPress()).state
    t = sm.transition(paused, PlaybackFailed(1, "mpv died", retryable=True))
    assert not any(isinstance(a, ScheduleRetry) for a in t.actions)


def test_retry_after_record_removed_is_ignored(sm):
    state = playing(sm)
    failed = sm.transition(state, PlaybackFailed(1, "x", retryable=True)).state
    gone = sm.transition(failed, RecordRemoved(A)).state
    assert sm.transition(gone, RetryPlayback(1)).actions == ()


# ------------------------------------------------------------------ removal_action: pause


@pytest.fixture
def pause_sm() -> StateMachine:
    return StateMachine(Policy(removal_action=RemovalAction.PAUSE))


def test_pause_mode_parks_the_track_on_removal(pause_sm):
    t = pause_sm.transition(playing(pause_sm), RecordRemoved(A))
    assert effects(t.actions) == [PausePlayback()]
    assert t.state.selection is None and t.state.parked.status is SelectionStatus.PAUSED
    assert led_pattern_for(t.state) is LedPattern.READY


def test_pause_mode_remount_waits_for_button_by_default(pause_sm):
    parked = pause_sm.transition(playing(pause_sm), RecordRemoved(A)).state
    t = pause_sm.transition(parked, placed(A))
    assert effects(t.actions) == []
    assert t.state.selection.status is SelectionStatus.PAUSED
    resumed = pause_sm.transition(t.state, ShortPress())
    assert effects(resumed.actions) == [ResumePlayback()]


def test_pause_mode_auto_resume_policy():
    sm = StateMachine(Policy(removal_action=RemovalAction.PAUSE, resume_policy=ResumePolicy.AUTO))
    parked = sm.transition(playing(sm), RecordRemoved(A)).state
    assert effects(sm.transition(parked, placed(A)).actions) == [ResumePlayback()]


def test_pause_mode_retrigger_restarts_from_the_beginning():
    sm = StateMachine(Policy(removal_action=RemovalAction.PAUSE, same_tag_retrigger=True))
    parked = sm.transition(playing(sm), RecordRemoved(A)).state
    kinds = [type(a) for a in effects(sm.transition(parked, placed(A)).actions)]
    assert kinds == [StopPlayback, PlayTrack]


def test_pause_mode_different_record_discards_the_parked_track(pause_sm):
    parked = pause_sm.transition(playing(pause_sm), RecordRemoved(A)).state
    t = pause_sm.transition(parked, placed(B, 2))
    assert [type(a) for a in effects(t.actions)] == [StopPlayback, PlayTrack]
    assert t.state.parked is None


# ------------------------------------------------------------------ optional tonearm gate


@pytest.fixture
def arm_sm() -> StateMachine:
    return StateMachine(Policy(tonearm_enabled=True))


def test_tonearm_disabled_ignores_hall_events(sm):
    state = playing(sm)
    assert sm.transition(state, TonearmMoved(False)).state == state


def test_tonearm_gate_cues_then_plays(arm_sm):
    lifted = replace(ready(arm_sm), tonearm_down=False)
    cued = arm_sm.transition(lifted, placed(A))
    assert effects(cued.actions) == [] and cued.state.selection.status is SelectionStatus.CUED
    lowered = arm_sm.transition(cued.state, TonearmMoved(True))
    assert [type(a) for a in effects(lowered.actions)] == [PlayTrack]
    lifted_again = arm_sm.transition(lowered.state, TonearmMoved(False))
    assert effects(lifted_again.actions) == [PausePlayback()]
    back = arm_sm.transition(lifted_again.state, TonearmMoved(True))
    assert effects(back.actions) == [ResumePlayback()]
