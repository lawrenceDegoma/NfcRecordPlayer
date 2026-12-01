"""Detector timing: stable reads, grace periods, swaps, stray tags and reader faults."""

from __future__ import annotations

from record_console.detector import DetectorPhase, DetectorSettings, TagDetector
from record_console.models import RecordPlaced, RecordRemoved

A = "04A22B7F1C6880"
B = "04000000000001"


def feed(det: TagDetector, reads: list[str | None], *, start: int = 0, step: int = 100):
    """Feed one read per poll interval; return (timestamp, event) pairs."""
    out = []
    for i, uid in enumerate(reads):
        t = start + i * step
        out += [(t, e) for e in det.observe(t, uid)]
    return out


def test_three_stable_reads_confirm_exactly_once():
    det = TagDetector()
    events = feed(det, [A, A, A, A, A, A])
    assert events == [(200, RecordPlaced(A))]
    assert det.phase is DetectorPhase.PRESENT


def test_two_reads_are_not_enough():
    det = TagDetector()
    assert feed(det, [A, A]) == []
    assert det.phase is DetectorPhase.CANDIDATE


def test_missed_reads_during_insertion_do_not_reset_the_count():
    det = TagDetector()
    events = feed(det, [A, None, A, None, A])
    assert events == [(400, RecordPlaced(A))]


def test_candidate_expires_after_grace_without_reads():
    det = TagDetector()
    feed(det, [A, A] + [None] * 8)
    assert det.phase is DetectorPhase.EMPTY
    # Starting over needs three fresh reads.
    assert feed(det, [A, A], start=2_000) == []


def test_short_dropout_keeps_record_and_long_one_removes_it_once():
    det = TagDetector(DetectorSettings(removal_grace_ms=650))
    feed(det, [A, A, A])  # confirmed at t=200
    # 600 ms of misses: 300..800 — last seen at 200, so 800-200 = 600 < 650.
    assert feed(det, [None] * 6, start=300) == []
    assert det.phase is DetectorPhase.REMOVAL_PENDING
    assert det.current == A
    # Seen again: back to PRESENT, no events.
    assert feed(det, [A], start=900) == []
    assert det.phase is DetectorPhase.PRESENT
    # Now gone for good: exactly one removal, at the first poll >= 650 ms later.
    events = feed(det, [None] * 20, start=1_000)
    assert events == [(1_600, RecordRemoved(A))]
    assert det.phase is DetectorPhase.EMPTY


def test_removal_is_reported_at_exactly_the_grace_boundary():
    det = TagDetector(DetectorSettings(removal_grace_ms=650))
    det.observe(0, A), det.observe(100, A), det.observe(200, A)
    assert det.observe(849, None) == []
    assert det.observe(850, None) == [RecordRemoved(A)]


def test_fast_swap_replaces_without_a_removal():
    det = TagDetector()
    feed(det, [A, A, A])
    # Lifted and replaced by B within the 650 ms grace.
    events = feed(det, [None, None, B, B, B, B], start=300)
    assert events == [(700, RecordPlaced(B, replaced=A))]
    assert det.current == B


def test_slow_swap_removes_then_places():
    det = TagDetector()
    feed(det, [A, A, A])
    events = feed(det, [None] * 8 + [B, B, B], start=300)
    assert [e for _, e in events] == [RecordRemoved(A), RecordPlaced(B)]


def test_stray_tag_cannot_hijack_a_mounted_record():
    det = TagDetector()
    feed(det, [A, A, A])
    # A second tag flickers in the field but A keeps being read in between.
    events = feed(det, [B, A, B, A, B, B, A, A], start=300)
    assert events == []
    assert det.current == A


def test_swap_grace_is_a_time_floor_independent_of_poll_rate():
    det = TagDetector(DetectorSettings(stable_reads=3, swap_grace_ms=150))
    feed(det, [A] * 50, step=20)  # A last read at t=980
    # Very fast polling: B read 3 times within 40 ms is not yet a swap…
    assert feed(det, [B, B, B], start=1_000, step=20) == []
    # …but once it has been seen for 150 ms it is.
    events = feed(det, [B] * 6, start=1_060, step=20)
    assert events == [(1_160, RecordPlaced(B, replaced=A))]


def test_same_uid_for_an_hour_never_reemits():
    det = TagDetector()
    events = feed(det, [A] * 36_000)  # one hour at 100 ms
    assert events == [(200, RecordPlaced(A))]


def test_fault_freezes_timers_and_recovery_grants_fresh_grace():
    det = TagDetector()
    feed(det, [A, A, A])
    det.fault()
    assert det.phase is DetectorPhase.FAULT
    # Recovery 30 s later: the record isn't removed just because time passed.
    det.recover(30_000)
    assert det.observe(30_100, None) == []
    assert det.observe(30_200, A) == []
    assert det.phase is DetectorPhase.PRESENT
    # If it really is gone, removal follows after the grace period.
    det.fault()
    det.recover(40_000)
    assert feed(det, [None] * 8, start=40_100)[-1][1] == RecordRemoved(A)


def test_startup_with_record_already_mounted_detects_once():
    det = TagDetector()
    assert feed(det, [A] * 10) == [(200, RecordPlaced(A))]


def test_single_read_setting():
    det = TagDetector(DetectorSettings(stable_reads=1))
    assert feed(det, [A]) == [(0, RecordPlaced(A))]
