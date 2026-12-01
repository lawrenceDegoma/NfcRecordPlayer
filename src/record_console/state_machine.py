"""Pure console state machine: ``(state, event) -> (state', actions)``.

No I/O happens here. The engine resolves tags against the catalog *before* calling
:meth:`StateMachine.transition` (so the event already carries the record) and executes
the returned actions *afterwards*, in order. Every rule in CLAUDE.md §1 and §6 maps to
one branch below; see ``docs/STATE_MACHINE.md`` for the full transition table.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from .config import (
    BehaviorConfig,
    ControlsConfig,
    RemovalAction,
    ResumePolicy,
)
from .models import (
    Booted,
    ConsoleState,
    Event,
    HoldFeedback,
    LongPress,
    MediaRef,
    Phase,
    PlaybackEnded,
    PlaybackFailed,
    ReaderFault,
    ReaderRecovered,
    RecordRemoved,
    RetryPlayback,
    Selection,
    SelectionStatus,
    ShortPress,
    ShutdownRequested,
    TagPlaced,
    TagProblem,
    TonearmMoved,
    VolumeTurned,
)

# --------------------------------------------------------------------------- actions


@dataclass(frozen=True, slots=True)
class PlayTrack:
    play_id: int
    media: MediaRef
    label: str


@dataclass(frozen=True, slots=True)
class PausePlayback:
    pass


@dataclass(frozen=True, slots=True)
class ResumePlayback:
    pass


@dataclass(frozen=True, slots=True)
class StopPlayback:
    pass


@dataclass(frozen=True, slots=True)
class SetVolume:
    level: int


@dataclass(frozen=True, slots=True)
class ScheduleRetry:
    play_id: int
    delay_ms: int


@dataclass(frozen=True, slots=True)
class PowerOff:
    pass


@dataclass(frozen=True, slots=True)
class ExitService:
    pass


@dataclass(frozen=True, slots=True)
class Log:
    """A human-readable note about *why* a transition happened."""

    message: str
    level: str = "info"


Action = (
    PlayTrack | PausePlayback | ResumePlayback | StopPlayback | SetVolume | ScheduleRetry | PowerOff | ExitService | Log
)


@dataclass(frozen=True, slots=True)
class Transition:
    state: ConsoleState
    actions: tuple[Action, ...] = ()


# --------------------------------------------------------------------------- LED mapping


class LedPattern(StrEnum):
    BOOTING = "booting"
    READY = "ready"
    PLAYING = "playing"
    PAUSED = "paused"
    ATTENTION = "attention"  # unknown or unconfigured record
    FAULT = "fault"
    HOLD = "hold"  # button held: shutdown arming
    SHUTDOWN = "shutdown"
    OFF = "off"


def led_pattern_for(state: ConsoleState) -> LedPattern:
    """The LED is a pure function of state — no transition ever sets it directly."""
    if state.phase is Phase.SHUTTING_DOWN:
        return LedPattern.SHUTDOWN
    if state.holding:
        return LedPattern.HOLD
    if state.phase is Phase.BOOTING:
        return LedPattern.BOOTING
    if not state.reader_ok:
        return LedPattern.FAULT
    sel = state.selection
    if sel is None:
        return LedPattern.READY
    return {
        SelectionStatus.PLAYING: LedPattern.PLAYING,
        SelectionStatus.PAUSED: LedPattern.PAUSED,
        SelectionStatus.ENDED: LedPattern.READY,
        SelectionStatus.CUED: LedPattern.READY,
        SelectionStatus.UNKNOWN_TAG: LedPattern.ATTENTION,
        SelectionStatus.UNCONFIGURED: LedPattern.ATTENTION,
        SelectionStatus.FAILED: LedPattern.FAULT,
    }[sel.status]


# --------------------------------------------------------------------------- policy


@dataclass(frozen=True, slots=True)
class Policy:
    removal_action: RemovalAction = RemovalAction.STOP
    same_tag_retrigger: bool = False
    resume_policy: ResumePolicy = ResumePolicy.ONLY_WITH_BUTTON
    retry_delays_ms: tuple[int, ...] = (1_000, 3_000, 8_000)
    volume_step: int = 4
    min_volume: int = 0
    max_volume: int = 85
    tonearm_enabled: bool = False

    @classmethod
    def from_config(cls, behavior: BehaviorConfig, controls: ControlsConfig, *, tonearm_enabled: bool) -> Policy:
        return cls(
            removal_action=behavior.removal_action,
            same_tag_retrigger=behavior.same_tag_retrigger,
            resume_policy=behavior.resume_after_pause_on_same_tag,
            retry_delays_ms=behavior.playback_retry_delays_ms,
            volume_step=controls.encoder_volume_step,
            min_volume=controls.min_volume,
            max_volume=controls.max_volume,
            tonearm_enabled=tonearm_enabled,
        )


_AUDIO_LOADED = {SelectionStatus.PLAYING, SelectionStatus.PAUSED}


class StateMachine:
    def __init__(self, policy: Policy | None = None):
        self.policy = policy or Policy()

    def initial_state(self, volume: int) -> ConsoleState:
        return ConsoleState(volume=self.clamp_volume(volume))

    def clamp_volume(self, level: int) -> int:
        return max(self.policy.min_volume, min(self.policy.max_volume, level))

    # ------------------------------------------------------------------ dispatch

    def transition(self, state: ConsoleState, event: Event) -> Transition:
        if state.phase is Phase.SHUTTING_DOWN:
            return Transition(state)  # terminal: ignore everything
        match event:
            case Booted():
                return self._booted(state)
            case TagPlaced():
                return self._placed(state, event)
            case RecordRemoved(uid=uid):
                return self._removed(state, uid)
            case ShortPress():
                return self._short_press(state)
            case HoldFeedback(active=active):
                return Transition(replace(state, holding=active))
            case LongPress():
                return self._shutdown(state, poweroff=True, why="long press")
            case ShutdownRequested(poweroff=poweroff, reason=reason):
                return self._shutdown(state, poweroff=poweroff, why=reason or "requested")
            case VolumeTurned(steps=steps):
                return self._volume(state, steps)
            case PlaybackEnded(play_id=play_id):
                return self._ended(state, play_id)
            case PlaybackFailed():
                return self._failed(state, event)
            case RetryPlayback(play_id=play_id):
                return self._retry(state, play_id)
            case ReaderFault(reason=reason):
                return Transition(
                    replace(state, reader_ok=False),
                    (Log(f"NFC reader fault: {reason}; playback continues", "warning"),),
                )
            case ReaderRecovered():
                return Transition(replace(state, reader_ok=True), (Log("NFC reader recovered"),))
            case TonearmMoved(down=down):
                return self._tonearm(state, down)
        return Transition(state)  # raw/irrelevant events (e.g. ButtonEdge) are no-ops

    # ------------------------------------------------------------------ handlers

    def _booted(self, state: ConsoleState) -> Transition:
        phase = Phase.SELECTED if state.selection else Phase.IDLE
        return Transition(replace(state, phase=phase), (SetVolume(state.volume), Log("ready")))

    def _start(self, state: ConsoleState, sel: Selection, why: str) -> Transition:
        """Begin playback of ``sel`` from the start, respecting the tonearm gate."""
        assert sel.media is not None
        if self.policy.tonearm_enabled and not state.tonearm_down:
            cued = replace(sel, status=SelectionStatus.CUED)
            return Transition(
                replace(state, phase=Phase.SELECTED, selection=cued),
                (Log(f"cued {sel.describe}: lower the tonearm to play"),),
            )
        play_id = state.next_play_id
        playing = replace(sel, status=SelectionStatus.PLAYING, play_id=play_id, detail="")
        return Transition(
            replace(state, phase=Phase.SELECTED, selection=playing, next_play_id=play_id + 1),
            (PlayTrack(play_id, sel.media, sel.describe), Log(f"{why}: {sel.describe}")),
        )

    def _placed(self, state: ConsoleState, ev: TagPlaced) -> Transition:
        current = state.selection
        if current is not None and current.uid == ev.uid:
            # Same tag reported again (e.g. after a reader reconnect): never restart.
            return Transition(state)

        actions: list[Action] = []
        if current is not None and current.status in _AUDIO_LOADED:
            actions.append(StopPlayback())
            actions.append(Log(f"replaced {current.describe}"))

        parked = state.parked
        if parked is not None:
            if parked.uid == ev.uid and ev.problem is None:
                state = replace(state, parked=None)
                return self._remounted(state, parked, ev, actions)
            if current is None or current.status not in _AUDIO_LOADED:
                actions.append(StopPlayback())
            state = replace(state, parked=None)

        if ev.problem is not None:
            status = (
                SelectionStatus.UNKNOWN_TAG
                if ev.problem in (TagProblem.UNKNOWN_TAG, TagProblem.RECORD_DISABLED)
                else SelectionStatus.UNCONFIGURED
            )
            sel = Selection(ev.uid, ev.record, ev.media, status, problem=ev.problem)
            actions.append(Log(f"{sel.describe}: {ev.problem.value} — not playing", "warning"))
            return Transition(replace(state, phase=Phase.SELECTED, selection=sel), tuple(actions))

        sel = Selection(ev.uid, ev.record, ev.media, SelectionStatus.PLAYING)
        t = self._start(state, sel, "placed")
        return Transition(t.state, tuple(actions) + t.actions)

    def _remounted(self, state: ConsoleState, parked: Selection, ev: TagPlaced, actions: list[Action]) -> Transition:
        """The record that was paused on removal (``removal_action: pause``) is back."""
        sel = replace(parked, record=ev.record or parked.record, media=ev.media or parked.media)
        if self.policy.same_tag_retrigger:
            t = self._start(state, sel, "re-mounted (retrigger)")
            return Transition(t.state, (*actions, StopPlayback(), *t.actions))
        gate_open = not self.policy.tonearm_enabled or state.tonearm_down
        if self.policy.resume_policy is ResumePolicy.AUTO and gate_open:
            resumed = replace(sel, status=SelectionStatus.PLAYING)
            return Transition(
                replace(state, phase=Phase.SELECTED, selection=resumed),
                (*actions, ResumePlayback(), Log(f"re-mounted, resuming {sel.describe}")),
            )
        paused = replace(sel, status=SelectionStatus.PAUSED)
        return Transition(
            replace(state, phase=Phase.SELECTED, selection=paused),
            (*actions, Log(f"re-mounted {sel.describe}: press the knob to resume")),
        )

    def _removed(self, state: ConsoleState, uid: str) -> Transition:
        sel = state.selection
        if sel is None or sel.uid != uid:
            return Transition(state)
        idle = replace(state, phase=Phase.IDLE, selection=None)
        if sel.status not in _AUDIO_LOADED:
            return Transition(idle, (Log(f"removed {sel.describe}"),))
        if self.policy.removal_action is RemovalAction.PAUSE:
            actions: tuple[Action, ...] = (Log(f"removed {sel.describe}: paused"),)
            if sel.status is SelectionStatus.PLAYING:
                actions = (PausePlayback(), *actions)
            parked = replace(sel, status=SelectionStatus.PAUSED)
            return Transition(replace(idle, parked=parked), actions)
        return Transition(idle, (StopPlayback(), Log(f"removed {sel.describe}: stopped")))

    def _short_press(self, state: ConsoleState) -> Transition:
        sel = state.selection
        if sel is None:
            return Transition(state, (Log("knob pressed with no record mounted: ignored"),))
        gate_open = not self.policy.tonearm_enabled or state.tonearm_down
        match sel.status:
            case SelectionStatus.PLAYING:
                return Transition(
                    replace(state, selection=replace(sel, status=SelectionStatus.PAUSED)),
                    (PausePlayback(), Log("paused")),
                )
            case SelectionStatus.PAUSED if gate_open:
                return Transition(
                    replace(state, selection=replace(sel, status=SelectionStatus.PLAYING)),
                    (ResumePlayback(), Log("resumed")),
                )
            case SelectionStatus.ENDED | SelectionStatus.FAILED if gate_open:
                return self._start(state, replace(sel, retries=0), "replay")
        return Transition(state)

    def _shutdown(self, state: ConsoleState, *, poweroff: bool, why: str) -> Transition:
        actions: list[Action] = [Log(f"shutting down ({why})", "warning")]
        if state.selection or state.parked:
            actions.append(StopPlayback())
        actions.append(PowerOff() if poweroff else ExitService())
        return Transition(replace(state, phase=Phase.SHUTTING_DOWN, holding=False), tuple(actions))

    def _volume(self, state: ConsoleState, steps: int) -> Transition:
        level = self.clamp_volume(state.volume + steps * self.policy.volume_step)
        if level == state.volume:
            return Transition(state)
        return Transition(replace(state, volume=level), (SetVolume(level),))

    def _ended(self, state: ConsoleState, play_id: int) -> Transition:
        sel = state.selection
        if sel is None or sel.play_id != play_id or sel.status not in _AUDIO_LOADED:
            return Transition(state)  # stale end-of-file from a replaced track
        return Transition(
            replace(state, selection=replace(sel, status=SelectionStatus.ENDED)),
            (Log(f"finished {sel.describe}; staying selected"),),
        )

    def _failed(self, state: ConsoleState, ev: PlaybackFailed) -> Transition:
        sel = state.selection
        if sel is None or sel.play_id != ev.play_id or sel.status not in _AUDIO_LOADED:
            return Transition(state)
        delays = self.policy.retry_delays_ms
        failed = replace(sel, status=SelectionStatus.FAILED, detail=ev.reason)
        # Only auto-retry music the listener expects to hear; a paused track stays quiet.
        if ev.retryable and sel.status is SelectionStatus.PLAYING and sel.retries < len(delays):
            delay = delays[sel.retries]
            failed = replace(failed, retries=sel.retries + 1)
            return Transition(
                replace(state, selection=failed),
                (
                    ScheduleRetry(ev.play_id, delay),
                    Log(f"playback failed ({ev.reason}); retry {sel.retries + 1} in {delay} ms", "warning"),
                ),
            )
        return Transition(
            replace(state, selection=failed),
            (Log(f"playback failed ({ev.reason}); press the knob to retry", "error"),),
        )

    def _retry(self, state: ConsoleState, play_id: int) -> Transition:
        sel = state.selection
        if sel is None or sel.play_id != play_id or sel.status is not SelectionStatus.FAILED:
            return Transition(state)
        return self._start(state, sel, f"retry {sel.retries}")

    def _tonearm(self, state: ConsoleState, down: bool) -> Transition:
        if not self.policy.tonearm_enabled:
            return Transition(state)
        state = replace(state, tonearm_down=down)
        sel = state.selection
        if sel is None:
            return Transition(state)
        if down:
            if sel.status in (SelectionStatus.CUED, SelectionStatus.ENDED):
                return self._start(state, sel, "tonearm lowered")
            if sel.status is SelectionStatus.PAUSED:
                return Transition(
                    replace(state, selection=replace(sel, status=SelectionStatus.PLAYING)),
                    (ResumePlayback(), Log("tonearm lowered: resumed")),
                )
        elif sel.status is SelectionStatus.PLAYING:
            return Transition(
                replace(state, selection=replace(sel, status=SelectionStatus.PAUSED)),
                (PausePlayback(), Log("tonearm lifted: paused")),
            )
        return Transition(state)
