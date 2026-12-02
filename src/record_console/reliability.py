"""Measure NFC reliability on the real stack-up: the hardware acceptance gate, in numbers.

Two pure, clock-driven analyzers feed off the same poll stream as playback and use the
same :class:`~record_console.detector.TagDetector`, so what they measure is what the
owner will experience:

``PlacementTrial``   one mount of one record at one angle. *Detect time* runs from the
                     reader's first read of the tag to confirmation (``stable_reads`` in
                     a row): the delay between the disc being seated and the music
                     starting. It doesn't depend on how quickly the person mounts it.
                     After confirmation the record must stay put for ``settle_ms``.
``StationaryCheck``  a record (or an empty platter) left alone for minutes: any
                     confirmed change is a spurious stop/start the owner would hear.

Both also gather read statistics: the read rate and the longest dropout. Comparing the
longest dropout with ``removal_grace_ms`` shows how close the mount is to a spurious stop.

The targets come from the spec and are deliberately not command-line options. If
the hardware misses them, fix the mount rather than relax the numbers.

Nothing here does I/O or reads the wall clock; :func:`render_markdown` takes the
timestamps it prints as strings.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from statistics import median

from .detector import DetectorSettings, TagDetector
from .models import RecordPlaced, RecordRemoved, redact_uid


@dataclass(frozen=True, slots=True)
class Targets:
    """Acceptance targets (CLAUDE.md §11 / HARDWARE_TESTS.md Gate A)."""

    detect_within_ms: int = 1_000
    first_attempt_rate: float = 0.95
    settle_ms: int = 3_000
    mount_timeout_ms: int = 60_000
    stationary_ms: int = 300_000
    #: warn when a dropout uses this share of ``removal_grace_ms`` or more
    gap_warning_ratio: float = 0.5


class Outcome(StrEnum):
    PASS = "pass"
    SLOW = "slow"  # confirmed, but later than the target
    UNSTABLE = "unstable"  # confirmed, then dropped or swapped while held still
    WRONG_TAG = "wrong tag"  # a different tag was confirmed
    MISSED = "missed"  # never confirmed before the timeout


@dataclass(frozen=True, slots=True)
class ReadStats:
    polls: int
    hits: int
    longest_gap_ms: int

    @property
    def read_rate(self) -> float:
        return self.hits / self.polls if self.polls else 0.0


class _ReadTracker:
    """Counts polls and reads of one UID and the longest dropout.

    A dropout is the time between two reads with at least one missed poll in between
    (or from the last read to the end). A tag read on every poll has no dropout.
    """

    def __init__(self, uid: str | None, start_ms: int):
        self.uid = uid
        self.polls = 0
        self.hits = 0
        self.last_hit = start_ms
        self.missed = False
        self.longest_gap = 0

    def observe(self, now_ms: int, uid: str | None) -> None:
        self.polls += 1
        if uid is not None and uid == self.uid:
            self.hits += 1
            if self.missed:
                self.longest_gap = max(self.longest_gap, now_ms - self.last_hit)
            self.last_hit = now_ms
            self.missed = False
        else:
            self.missed = True

    def finish(self, now_ms: int) -> ReadStats:
        tail = now_ms - self.last_hit if self.uid is not None and self.missed else 0
        return ReadStats(self.polls, self.hits, max(self.longest_gap, tail))


# --------------------------------------------------------------------------- placement


@dataclass(frozen=True, slots=True)
class TrialResult:
    outcome: Outcome
    detect_ms: int | None  # first read → confirmed
    confirmed_uid: str | None
    false_starts: int  # runs of reads that faded out before the confirming one
    held: ReadStats | None  # reads while the record was held still after confirmation
    detail: str = ""

    @property
    def passed(self) -> bool:
        return self.outcome is Outcome.PASS


class PlacementTrial:
    """One mount of one record. Feed every poll; returns a result once decided.

    Start it with the platter empty. ``expected_uid`` is the record's enrolled tag.
    """

    def __init__(self, expected_uid: str, settings: DetectorSettings, targets: Targets, start_ms: int):
        self.expected = expected_uid
        self.settings = settings
        self.targets = targets
        self.start_ms = start_ms
        self._detector = TagDetector(settings)
        self._run_uid: str | None = None
        self._run_start = 0
        self._last_read = 0
        self._false_starts = 0
        self._reads = 0
        self._confirmed_at: int | None = None
        self._detect_ms = 0
        self._held: _ReadTracker | None = None
        self.result: TrialResult | None = None

    @property
    def confirmed(self) -> bool:
        return self._confirmed_at is not None

    def observe(self, now_ms: int, uid: str | None) -> TrialResult | None:
        if self.result is not None:
            return self.result
        if uid is not None:
            self._track_run(now_ms, uid)
        events = self._detector.observe(now_ms, uid)

        if self._confirmed_at is None:
            for event in events:
                if isinstance(event, RecordPlaced):
                    return self._on_confirmed(now_ms, event.uid)
            if now_ms - self.start_ms >= self.targets.mount_timeout_ms:
                detail = (
                    "the reader never saw a tag"
                    if self._reads == 0
                    else f"read {self._reads}× but never {self.settings.stable_reads} in a row"
                )
                return self._finish(Outcome.MISSED, None, None, detail)
            return None

        assert self._held is not None
        self._held.observe(now_ms, uid)
        for event in events:
            if isinstance(event, RecordRemoved):
                return self._finish(Outcome.UNSTABLE, self.expected, self._held.finish(now_ms), "dropped while held")
            if isinstance(event, RecordPlaced):
                detail = f"switched to {redact_uid(event.uid)} while held"
                return self._finish(Outcome.UNSTABLE, self.expected, self._held.finish(now_ms), detail)
        if now_ms - self._confirmed_at >= self.targets.settle_ms:
            slow = self._detect_ms > self.targets.detect_within_ms
            outcome = Outcome.SLOW if slow else Outcome.PASS
            detail = f"over the {self.targets.detect_within_ms} ms target" if slow else ""
            return self._finish(outcome, self.expected, self._held.finish(now_ms), detail)
        return None

    def _track_run(self, now_ms: int, uid: str) -> None:
        """A *run* is a stretch of reads of one UID that the detector would keep counting."""
        self._reads += 1
        fresh = uid != self._run_uid or now_ms - self._last_read >= self.settings.removal_grace_ms
        if fresh:
            if self._run_uid is not None and self._confirmed_at is None:
                self._false_starts += 1
            self._run_uid = uid
            self._run_start = now_ms
        self._last_read = now_ms

    def _on_confirmed(self, now_ms: int, uid: str) -> TrialResult | None:
        self._detect_ms = now_ms - self._run_start
        if uid != self.expected:
            return self._finish(Outcome.WRONG_TAG, uid, None, f"read {redact_uid(uid)} instead")
        self._confirmed_at = now_ms
        self._held = _ReadTracker(uid, now_ms)
        return None

    def _finish(self, outcome: Outcome, uid: str | None, held: ReadStats | None, detail: str) -> TrialResult:
        detect = self._detect_ms if outcome is not Outcome.MISSED else None
        self.result = TrialResult(outcome, detect, uid, self._false_starts, held, detail)
        return self.result


# --------------------------------------------------------------------------- stationary


@dataclass(frozen=True, slots=True)
class StationaryResult:
    expected_uid: str | None  # None = empty platter
    duration_ms: int
    changes: tuple[str, ...]  # human-readable, with offsets
    reads: ReadStats
    stray_reads: int  # reads of any other tag (shelf, sleeve, neighbour)

    @property
    def passed(self) -> bool:
        return not self.changes


class StationaryCheck:
    """Leave the platter alone for ``duration_ms``; every confirmed change is a failure.

    With ``expected_uid`` the record should be mounted (its confirmation at the start is
    the baseline, not a change). With ``None`` the platter must stay empty.
    """

    def __init__(self, expected_uid: str | None, settings: DetectorSettings, start_ms: int, duration_ms: int):
        self.expected = expected_uid
        self.start_ms = start_ms
        self.duration_ms = duration_ms
        self._detector = TagDetector(settings)
        self._tracker = _ReadTracker(expected_uid, start_ms)
        self._baseline_confirmed = expected_uid is None
        self._changes: list[str] = []
        self._stray = 0
        self.result: StationaryResult | None = None

    @property
    def elapsed_changes(self) -> int:
        return len(self._changes)

    def stats(self, now_ms: int) -> ReadStats:
        return self._tracker.finish(now_ms)

    def observe(self, now_ms: int, uid: str | None) -> StationaryResult | None:
        if self.result is not None:
            return self.result
        self._tracker.observe(now_ms, uid)
        if uid is not None and uid != self.expected:
            self._stray += 1
        at = _clock(now_ms - self.start_ms)
        for event in self._detector.observe(now_ms, uid):
            if isinstance(event, RecordPlaced):
                if not self._baseline_confirmed and event.uid == self.expected and not self._changes:
                    self._baseline_confirmed = True
                    continue
                self._changes.append(f"{at} placed {redact_uid(event.uid)}")
            elif isinstance(event, RecordRemoved):
                self._changes.append(f"{at} removed {redact_uid(event.uid)}")
        if now_ms - self.start_ms >= self.duration_ms:
            changes = list(self._changes)
            if not self._baseline_confirmed:
                changes.insert(0, "the mounted record was never confirmed")
            self.result = StationaryResult(
                self.expected, now_ms - self.start_ms, tuple(changes), self._tracker.finish(now_ms), self._stray
            )
        return self.result


# --------------------------------------------------------------------------- reporting


@dataclass(frozen=True, slots=True)
class TrialEntry:
    number: int
    slug: str
    uid: str
    angle: int
    at: str  # wall-clock time, formatted by the caller
    result: TrialResult


@dataclass(frozen=True, slots=True)
class StationaryEntry:
    number: int | None  # None = empty-platter check
    slug: str | None
    at: str
    result: StationaryResult


@dataclass(slots=True)
class Summary:
    trials: int = 0
    passes: int = 0
    stationary: int = 0
    stationary_failures: int = 0
    spurious_changes: int = 0
    detect_ms: list[int] = field(default_factory=list)
    worst_gap_ms: int = 0
    rate: float = 0.0
    detection_ok: bool = False
    stationary_ok: bool = True

    @property
    def meets_targets(self) -> bool:
        return self.trials > 0 and self.detection_ok and self.stationary_ok


def summarize(trials: Sequence[TrialEntry], stationary: Sequence[StationaryEntry], targets: Targets) -> Summary:
    s = Summary(trials=len(trials), stationary=len(stationary))
    for t in trials:
        r = t.result
        s.passes += r.passed
        if r.detect_ms is not None and r.outcome is not Outcome.WRONG_TAG:
            s.detect_ms.append(r.detect_ms)
        if r.held is not None:
            s.worst_gap_ms = max(s.worst_gap_ms, r.held.longest_gap_ms)
    for e in stationary:
        if not e.result.passed:
            s.stationary_failures += 1
        s.spurious_changes += len(e.result.changes)
        if e.result.expected_uid is not None:
            s.worst_gap_ms = max(s.worst_gap_ms, e.result.reads.longest_gap_ms)
    s.rate = s.passes / s.trials if s.trials else 0.0
    s.detection_ok = s.trials > 0 and s.rate >= targets.first_attempt_rate
    s.stationary_ok = s.stationary_failures == 0
    return s


def gap_warning(summary: Summary, settings: DetectorSettings, targets: Targets) -> str | None:
    """Advice when dropouts come close to the removal grace (a spurious stop in waiting)."""
    grace = settings.removal_grace_ms
    if summary.worst_gap_ms < grace * targets.gap_warning_ratio:
        return None
    share = summary.worst_gap_ms / grace
    return (
        f"the longest dropout was {summary.worst_gap_ms} ms, {share:.0%} of the {grace} ms removal grace. "
        "Improve the mount (tag position, window thickness, puck material) rather than "
        "raising removal_grace_ms."
    )


def cell(result: TrialResult | None) -> str:
    """Compact Gate A table cell: ``✓ 0.31 s`` / ``✗ slow 1.42 s`` / ``✗ missed``."""
    if result is None:
        return ""
    if result.passed:
        return f"✓ {_seconds(result.detect_ms)}"
    if result.outcome is Outcome.SLOW:
        return f"✗ slow {_seconds(result.detect_ms)}"
    return f"✗ {result.outcome.value}"


def stationary_cell(result: StationaryResult | None) -> str:
    if result is None:
        return ""
    count = len(result.changes)
    verdict = "✓ 0" if result.passed else f"✗ {count}"
    return f"{verdict} ({_clock(result.duration_ms)}, {result.reads.read_rate:.0%} reads)"


def render_markdown(
    *,
    meta: dict[str, str],
    records: Sequence[tuple[int, str, str]],
    angles: Sequence[int],
    trials: Sequence[TrialEntry],
    stationary: Sequence[StationaryEntry],
    settings: DetectorSettings,
    poll_interval_ms: int,
    targets: Targets,
    interrupted: bool = False,
) -> str:
    """The test log: a Gate A table ready to paste, then every measurement behind it.

    ``records`` is ``(number, slug, uid)`` for each record in the plan. UIDs are always
    redacted in the output.
    """
    s = summarize(trials, stationary, targets)
    lines = ["# NFC reliability report", ""]
    lines += [f"- {key}: {value}" for key, value in meta.items()]
    lines += [
        f"- Detector: poll {poll_interval_ms} ms · stable reads {settings.stable_reads} · "
        f"removal grace {settings.removal_grace_ms} ms · swap grace {settings.swap_grace_ms} ms",
        f"- Targets: ≥ {targets.first_attempt_rate:.0%} first-attempt detection within "
        f"{targets.detect_within_ms / 1000:g} s · no changes while stationary",
        "",
        "## Result",
        "",
    ]
    if interrupted:
        lines += ["**Incomplete:** the run was stopped before every test finished.", ""]
    if s.trials:
        mark = "✓" if s.detection_ok else "✗"
        lines.append(f"- {mark} First-attempt detection: {s.passes}/{s.trials} ({s.rate:.0%})")
    if s.detect_ms:
        lines.append(
            f"- Detect time: median {_seconds(int(median(s.detect_ms)))}, slowest {_seconds(max(s.detect_ms))}"
        )
    if s.stationary:
        mark = "✓" if s.stationary_ok else "✗"
        lines.append(
            f"- {mark} Stationary tests: {s.stationary - s.stationary_failures}/{s.stationary} with no changes "
            f"({s.spurious_changes} spurious change{'s' if s.spurious_changes != 1 else ''})"
        )
    if s.trials or any(e.result.expected_uid for e in stationary):
        lines.append(
            f"- Longest dropout while mounted: {s.worst_gap_ms} ms (removal grace {settings.removal_grace_ms} ms)"
        )
    warning = gap_warning(s, settings, targets)
    if warning:
        lines.append(f"- ! Margin: {warning}")
    if s.trials:
        verdict = "meets the targets" if s.meets_targets else "does not meet the targets yet"
        if interrupted:
            verdict += " so far"
        lines += ["", f"**Verdict: {verdict}.**"]

    if records:
        by_cell = {(t.slug, t.angle): t.result for t in trials}
        soak = {e.slug: e.result for e in stationary if e.slug is not None}
        notes: dict[str, list[str]] = {}
        for t in trials:
            if t.result.detail and not t.result.passed:
                notes.setdefault(t.slug, []).append(f"{t.angle}°: {t.result.detail}")
        head = ["#", "Slug", "Tag UID (redacted)", *(f"{a}°" for a in angles), "Stationary: changes?", "Notes"]
        lines += ["", "## Gate A table", "", _md_row(head), _md_row(["---:"] + ["---"] * (len(head) - 1))]
        for number, slug, uid in records:
            row = [str(number), slug, redact_uid(uid)]
            row += [cell(by_cell.get((slug, a))) for a in angles]
            row += [stationary_cell(soak.get(slug)), "; ".join(notes.get(slug, []))]
            lines.append(_md_row(row))

    if trials:
        head = ["Time", "#", "Slug", "Angle", "Result", "Detect", "Reads held", "Longest gap", "Notes"]
        lines += ["", "## Every placement", "", _md_row(head), _md_row(["---"] * len(head))]
        for t in trials:
            r = t.result
            notes_cell = r.detail
            if r.false_starts:
                fs = f"{r.false_starts} faded read run{'s' if r.false_starts > 1 else ''} first"
                notes_cell = f"{notes_cell}; {fs}" if notes_cell else fs
            lines.append(
                _md_row(
                    [
                        t.at,
                        str(t.number),
                        t.slug,
                        f"{t.angle}°",
                        r.outcome.value,
                        _seconds(r.detect_ms) if r.detect_ms is not None else "–",
                        f"{r.held.read_rate:.0%}" if r.held else "–",
                        f"{r.held.longest_gap_ms} ms" if r.held else "–",
                        notes_cell,
                    ]
                )
            )

    if stationary:
        head = ["Time", "Platter", "Duration", "Changes", "Reads", "Longest gap", "Stray reads"]
        lines += ["", "## Stationary tests", "", _md_row(head), _md_row(["---"] * len(head))]
        for e in stationary:
            r = e.result
            platter = f"{e.number} {e.slug}" if e.slug else "empty (shelf check)"
            lines.append(
                _md_row(
                    [
                        e.at,
                        platter,
                        _clock(r.duration_ms),
                        "none" if r.passed else "<br>".join(r.changes),
                        f"{r.reads.read_rate:.0%}" if r.expected_uid else "–",
                        f"{r.reads.longest_gap_ms} ms" if r.expected_uid else "–",
                        str(r.stray_reads),
                    ]
                )
            )

    lines += [
        "",
        "## How to read this",
        "",
        "- **Detect** is the time from the reader's first read of the tag to confirmation: how long "
        "the owner waits for music after seating the disc. Mounting speed doesn't count.",
        "- **Faded read runs** are reads that stopped before the tag was confirmed, usually the disc "
        "passing the window on the way in. Frequent ones at one angle point to a weak spot.",
        "- **Longest gap** is the longest stretch without a read while the record sat still. "
        "Past the removal grace the music would stop, so keep it well under.",
        "- UIDs are redacted. Full UIDs live only in the database (`record-console export`).",
        "",
    ]
    return "\n".join(lines)


def _md_row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def _seconds(ms: int | None) -> str:
    return "–" if ms is None else f"{ms / 1000:.2f} s"


def _clock(ms: int) -> str:
    total = max(0, ms) // 1000
    return f"{total // 60}:{total % 60:02d}"
