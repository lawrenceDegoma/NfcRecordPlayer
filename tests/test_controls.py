"""Encoder decoding, button debounce, short vs long press, and volume bounds."""

from __future__ import annotations

import pytest

from record_console.config import EncoderMode
from record_console.controls import ButtonInterpreter, QuadratureDecoder, TonearmInterpreter
from record_console.models import HoldFeedback, LongPress, ShortPress, TonearmMoved

# Raw (A, B) levels with pull-ups; a detent rests at (1, 1).
CW_CYCLE = [(0, 1), (0, 0), (1, 0), (1, 1)]
CCW_CYCLE = [(1, 0), (0, 0), (0, 1), (1, 1)]


def spin(decoder: QuadratureDecoder, sequence) -> int:
    return sum(decoder.update(a, b) for a, b in sequence)


# ------------------------------------------------------------------ encoder


def test_full_step_clockwise_and_counterclockwise():
    d = QuadratureDecoder(EncoderMode.FULL_STEP)
    assert spin(d, CW_CYCLE * 5) == 5
    assert spin(d, CCW_CYCLE * 3) == -3


def test_each_detent_counts_once_on_the_final_transition():
    d = QuadratureDecoder()
    assert [d.update(a, b) for a, b in CW_CYCLE] == [0, 0, 0, 1]


def test_contact_chatter_is_ignored():
    d = QuadratureDecoder()
    # Bouncing on the first edge, then completing a clean detent.
    chatter = [(0, 1), (1, 1), (0, 1), (1, 1), (0, 1), (0, 0), (0, 1), (0, 0), (1, 0), (1, 1)]
    assert spin(d, chatter) == 1
    # Bounce that never completes the cycle produces nothing.
    assert spin(d, [(0, 1), (1, 1)] * 20) == 0


def test_invalid_jumps_do_not_count():
    d = QuadratureDecoder()
    assert spin(d, [(0, 0), (1, 1), (0, 0), (1, 1)]) == 0


def test_reverse_flips_direction():
    d = QuadratureDecoder(reverse=True)
    assert spin(d, CW_CYCLE * 2) == -2


def test_half_step_counts_at_both_rest_positions():
    d = QuadratureDecoder(EncoderMode.HALF_STEP)
    assert spin(d, [(0, 1), (0, 0)]) == 1  # 11 → 00
    assert spin(d, [(1, 0), (1, 1)]) == 1  # 00 → 11
    assert spin(d, [(1, 0), (0, 0), (0, 1), (1, 1)]) == -2


# ------------------------------------------------------------------ button


def drive(btn: ButtonInterpreter, edges, until: int, step: int = 5):
    """Apply (time, pressed) edges and poll every ``step`` ms; collect (t, event)."""
    out = []
    edges = sorted(edges)
    i = 0
    for t in range(0, until + 1, step):
        while i < len(edges) and edges[i][0] <= t:
            out += [(t, e) for e in btn.edge(edges[i][1], edges[i][0])]
            i += 1
        out += [(t, e) for e in btn.poll(t)]
    return out


def events(pairs):
    return [e for _, e in pairs]


def test_short_press_fires_once_on_release():
    btn = ButtonInterpreter()
    assert events(drive(btn, [(0, True), (150, False)], 1_000)) == [ShortPress()]


def test_long_press_fires_while_held_and_release_is_silent():
    btn = ButtonInterpreter(long_press_ms=3_000, hold_feedback_ms=1_000)
    out = drive(btn, [(0, True), (5_000, False)], 6_000)
    assert events(out) == [HoldFeedback(True), LongPress()]
    long_at = next(t for t, e in out if isinstance(e, LongPress))
    assert 3_000 <= long_at <= 3_030  # fires at the threshold, not on release


def test_releasing_between_feedback_and_long_press_is_a_short_press():
    btn = ButtonInterpreter(long_press_ms=3_000, hold_feedback_ms=1_000)
    out = events(drive(btn, [(0, True), (2_000, False)], 3_500))
    assert out == [HoldFeedback(True), HoldFeedback(False), ShortPress()]


def test_long_press_is_measured_from_the_first_edge_not_after_debounce():
    btn = ButtonInterpreter(debounce_ms=25, long_press_ms=3_000)
    out = drive(btn, [(0, True)], 3_100, step=1)
    assert next(t for t, e in out if isinstance(e, LongPress)) == 3_000


def test_bouncy_contacts_produce_one_press():
    btn = ButtonInterpreter(debounce_ms=25)
    bounce_in = [(0, True), (2, False), (4, True), (7, False), (9, True)]
    bounce_out = [(200, False), (202, True), (204, False), (207, True), (209, False)]
    assert events(drive(btn, bounce_in + bounce_out, 600, step=1)) == [ShortPress()]


def test_glitch_shorter_than_debounce_is_ignored():
    btn = ButtonInterpreter(debounce_ms=25)
    assert events(drive(btn, [(0, True), (10, False)], 500, step=1)) == []


def test_deadline_tells_the_engine_when_to_poll():
    btn = ButtonInterpreter(debounce_ms=25, long_press_ms=3_000, hold_feedback_ms=1_000)
    assert btn.deadline() is None
    btn.edge(True, 100)
    assert btn.deadline() == 125  # settle
    btn.poll(125)
    assert btn.deadline() == 1_100  # hold feedback
    btn.poll(1_100)
    assert btn.deadline() == 3_100  # long press
    btn.poll(3_100)
    assert btn.deadline() is None


# ------------------------------------------------------------------ tonearm


def test_tonearm_debounce():
    arm = TonearmInterpreter(debounce_ms=60, initial_down=True)
    assert arm.edge(False, 0) == []
    assert arm.edge(True, 20) == []  # flicker
    assert arm.poll(200) == []
    assert arm.edge(False, 300) == []
    assert arm.poll(360) == [TonearmMoved(False)]


# ------------------------------------------------------------------ volume through the whole console


def test_volume_bounds_are_respected_end_to_end(rig):
    rig.turn(+50)
    assert rig.state.volume == 85
    assert rig.backend.volume == 85
    rig.turn(-100)
    assert rig.state.volume == 0
    rig.turn(+1)
    assert rig.state.volume == 4


@pytest.mark.parametrize("steps, expected", [(1, 44), (-1, 36), (3, 52)])
def test_volume_step_size(rig, steps, expected):
    rig.turn(steps)
    assert rig.state.volume == expected


def test_controls_work_with_no_record_and_while_playing(rig):
    rig.turn(+1)
    rig.press()  # no record: ignored, no crash
    assert rig.state.selection is None
    rig.place(1)
    rig.turn(+1)
    rig.press()
    assert rig.status.value == "paused"
    assert rig.state.volume == 48
