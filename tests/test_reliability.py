"""NFC reliability test: pure analyzers, the guided CLI run and its report."""

from __future__ import annotations

import io

import pytest

import record_console.cli as cli
from record_console.cli import NfcTestRun, Ui, main, run_nfc_test
from record_console.config import load_config
from record_console.detector import DetectorSettings
from record_console.reliability import (
    Outcome,
    PlacementTrial,
    StationaryCheck,
    StationaryEntry,
    Targets,
    TrialEntry,
    render_markdown,
    summarize,
)
from record_console.term import Style
from support import CATALOG, FakeClock, configured_repo, sim_tag

SETTINGS = DetectorSettings()  # 3 reads, 650 ms grace, 150 ms swap grace
TARGETS = Targets()
POLL = 100
TAG = sim_tag(2)
OTHER = sim_tag(7)


def feed(analyzer, start: int, pattern: list[str | None], *, step: int = POLL):
    """Feed one observation per poll; returns the first result and the time it came."""
    now = start
    for uid in pattern:
        result = analyzer.observe(now, uid)
        if result is not None:
            return result, now
        now += step
    return None, now


def held(n: int, uid: str | None = TAG) -> list[str | None]:
    return [uid] * n


# ------------------------------------------------------------------ placement


def test_clean_mount_passes_with_detect_time_from_the_first_read():
    trial = PlacementTrial(TAG, SETTINGS, TARGETS, start_ms=0)
    # 4 s of a person fiddling with the puck (nothing read), then the tag is seated.
    result, _ = feed(trial, 0, [None] * 40 + held(40))
    assert result.outcome is Outcome.PASS
    assert result.detect_ms == 200  # reads at +0, +100, +200 → confirmed on the third
    assert result.held.read_rate == 1.0 and result.held.longest_gap_ms == 0
    assert result.false_starts == 0


def test_intermittent_reads_are_slow_not_a_pass():
    trial = PlacementTrial(TAG, SETTINGS, TARGETS, start_ms=0)
    # Read every 6th poll: never a 650 ms gap, but three reads take 1.2 s.
    sparse = [TAG if i % 6 == 0 else None for i in range(13)] + held(40)
    result, _ = feed(trial, 0, sparse)
    assert result.outcome is Outcome.SLOW and result.detect_ms == 1200
    assert "1000 ms target" in result.detail


def test_a_faded_run_before_seating_is_noted_but_timing_starts_at_the_confirming_run():
    trial = PlacementTrial(TAG, SETTINGS, TARGETS, start_ms=0)
    result, _ = feed(trial, 0, [TAG, None, None, None, None, None, None, None, None] + held(40))
    assert result.outcome is Outcome.PASS and result.detect_ms == 200 and result.false_starts == 1


@pytest.mark.parametrize(
    ("pattern", "detail"),
    [([None] * 700, "never saw a tag"), ([TAG] + [None] * 10, "never 3 in a row")],
)
def test_nothing_confirmed_before_the_timeout_is_missed(pattern, detail):
    trial = PlacementTrial(TAG, SETTINGS, TARGETS, start_ms=0)
    result, at = feed(trial, 0, pattern + [None] * 700)
    assert result.outcome is Outcome.MISSED and result.detect_ms is None
    assert detail in result.detail and at == TARGETS.mount_timeout_ms


def test_another_records_tag_is_a_wrong_tag():
    trial = PlacementTrial(TAG, SETTINGS, TARGETS, start_ms=0)
    result, _ = feed(trial, 0, held(5, OTHER))
    assert result.outcome is Outcome.WRONG_TAG and result.confirmed_uid == OTHER
    assert OTHER not in result.detail  # redacted


def test_dropping_out_while_held_still_is_unstable():
    trial = PlacementTrial(TAG, SETTINGS, TARGETS, start_ms=0)
    result, _ = feed(trial, 0, held(10) + [None] * 7 + held(30))
    assert result.outcome is Outcome.UNSTABLE and "dropped" in result.detail


def test_short_dropouts_while_held_pass_and_report_the_gap():
    trial = PlacementTrial(TAG, SETTINGS, TARGETS, start_ms=0)
    result, _ = feed(trial, 0, held(10) + [None] * 4 + held(30))
    assert result.outcome is Outcome.PASS and result.held.longest_gap_ms == 500


# ------------------------------------------------------------------ stationary


def test_stationary_record_with_brief_misses_has_no_changes():
    check = StationaryCheck(TAG, SETTINGS, start_ms=0, duration_ms=60_000)
    pattern = [None if i % 50 in (10, 11, 12) else TAG for i in range(700)]
    result, _ = feed(check, 0, pattern)
    assert result.passed and result.reads.longest_gap_ms == 400 and 0.9 < result.reads.read_rate < 1


def test_a_dropout_past_the_grace_is_two_changes():
    check = StationaryCheck(TAG, SETTINGS, start_ms=0, duration_ms=10_000)
    result, _ = feed(check, 0, held(30) + [None] * 8 + held(80))
    assert not result.passed
    assert [c.split(" ", 1)[1] for c in result.changes] == [
        f"removed {TAG[:2]}…{TAG[-4:]}",
        f"placed {TAG[:2]}…{TAG[-4:]}",
    ]


def test_a_record_that_never_confirms_fails_the_stationary_check():
    check = StationaryCheck(TAG, SETTINGS, start_ms=0, duration_ms=5_000)
    result, _ = feed(check, 0, [None] * 60)
    assert not result.passed and "never confirmed" in result.changes[0]


def test_empty_platter_ignores_a_stray_read_but_fails_on_a_confirmed_one():
    check = StationaryCheck(None, SETTINGS, start_ms=0, duration_ms=5_000)
    result, _ = feed(check, 0, [None] * 20 + [OTHER] + [None] * 40)
    assert result.passed and result.stray_reads == 1
    check = StationaryCheck(None, SETTINGS, start_ms=0, duration_ms=5_000)
    result, _ = feed(check, 0, [None] * 20 + held(3, OTHER) + [None] * 40)
    assert not result.passed and len(result.changes) == 2


# ------------------------------------------------------------------ summary & report


def _entries():
    good = PlacementTrial(TAG, SETTINGS, TARGETS, 0)
    good_result, _ = feed(good, 0, held(40))
    slow = PlacementTrial(TAG, SETTINGS, TARGETS, 0)
    slow_result, _ = feed(slow, 0, [TAG if i % 6 == 0 else None for i in range(13)] + held(40))
    trials = [TrialEntry(2, "mj-beat-it", TAG, angle, "12:00:00", good_result) for angle in (0, 90, 180)]
    trials.append(TrialEntry(2, "mj-beat-it", TAG, 270, "12:01:00", slow_result))
    soak, _ = feed(StationaryCheck(TAG, SETTINGS, 0, 3_000), 0, held(40))
    return trials, [StationaryEntry(2, "mj-beat-it", "12:02:00", soak)]


def test_summary_applies_the_95_percent_target():
    trials, soaks = _entries()
    s = summarize(trials, soaks, TARGETS)
    assert (s.passes, s.trials, s.rate) == (3, 4, 0.75)
    assert not s.detection_ok and s.stationary_ok and not s.meets_targets
    s = summarize(trials[:3], soaks, TARGETS)
    assert s.meets_targets


def test_report_has_a_gate_a_row_and_never_a_full_uid():
    trials, soaks = _entries()
    text = render_markdown(
        meta={"Build": "record-console test"},
        records=[(2, "mj-beat-it", TAG)],
        angles=[0, 90, 180, 270],
        trials=trials,
        stationary=soaks,
        settings=SETTINGS,
        poll_interval_ms=POLL,
        targets=TARGETS,
    )
    assert TAG not in text
    row = next(line for line in text.splitlines() if line.startswith("| 2 | mj-beat-it"))
    assert "✓ 0.20 s" in row and "✗ slow 1.20 s" in row and "✓ 0 (0:03, 100% reads)" in row
    assert "3/4 (75%)" in text and "does not meet the targets yet" in text


# ------------------------------------------------------------------ guided run


class BenchPerson:
    """A fake person at the bench who reacts to the test's prompts, slowly, like a human."""

    def __init__(self, clock: FakeClock, mounts: list[str], *, mount_ms: int = 4_000, lift_ms: int = 1_500):
        self.clock = clock
        self.mounts = list(mounts)
        self.mount_ms = mount_ms
        self.lift_ms = lift_ms
        self.present: str | None = None
        self.pending: list[tuple[int, str | None]] = []
        self.miss = lambda now, uid: False
        self.closed = False

    def hear(self, text: str) -> None:
        now = self.clock()
        if "Mount it at" in text:
            self.pending.append((now + self.mount_ms, self.mounts.pop(0)))
        elif "Lift the record off" in text or "Clear the platter" in text:
            self.pending.append((now + self.lift_ms, None))

    def read_uid(self, timeout_s: float) -> str | None:
        now = self.clock()
        while self.pending and self.pending[0][0] <= now:
            self.present = self.pending.pop(0)[1]
        if self.present is not None and self.miss(now, self.present):
            return None
        return self.present

    def close(self) -> None:
        self.closed = True


class Ears(io.StringIO):
    def __init__(self, person: BenchPerson):
        super().__init__()
        self.person = person

    def write(self, text: str) -> int:
        self.person.hear(text)
        return super().write(text)


@pytest.fixture
def bench(catalog_rows):
    clock = FakeClock()
    repo = configured_repo(catalog_rows)
    records = repo.list_records()[:2]

    def make(mounts: list[str]):
        person = BenchPerson(clock, mounts)
        out = Ears(person)
        return person, out, Ui(Style(False), out=out, err=out)

    def sleep(seconds: float) -> None:
        clock.advance(int(seconds * 1000))

    yield clock, records, make, sleep
    repo.close()


def test_guided_run_measures_every_angle_and_the_stationary_test(bench):
    clock, records, make, sleep = bench
    person, out, ui = make([r.tag_uid for r in records for _ in range(2)])
    run = run_nfc_test(
        person,
        records,
        [0, 90],
        load_config(None),
        ui,
        NfcTestRun(),
        soak_ms=20_000,
        empty_ms=10_000,
        clock_ms=clock,
        sleep=sleep,
    )
    outcomes = [(t.number, t.angle, t.result.outcome) for t in run.trials]
    assert outcomes == [(n, a, Outcome.PASS) for n in (1, 2) for a in (0, 90)]
    assert run.trials[0].result.detect_ms == 200  # mounting took 4 s; detect time doesn't count it
    assert [e.slug for e in run.stationary] == [None, records[0].slug, records[1].slug]
    assert all(e.result.passed for e in run.stationary)
    text = out.getvalue()
    assert "Lift the record off and turn it to 90°" in text and "no changes in 0:20" in text


def test_cli_saves_a_report_and_fails_when_targets_are_missed(tmp_path, monkeypatch, bench, capsys):
    clock, records, make, sleep = bench
    db = tmp_path / "records.db"
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"paths:\n  database: {db}\n  media_root: {tmp_path}\n", encoding="utf-8")
    monkeypatch.setenv("NO_COLOR", "1")
    assert main(["--config", str(cfg), "init-db"]) == 0
    assert main(["--config", str(cfg), "seed", "--csv", str(CATALOG)]) == 0
    assert main(["--config", str(cfg), "assign", "2", TAG, "--yes"]) == 0
    capsys.readouterr()

    person = BenchPerson(clock, [TAG, OTHER])  # second mount: the wrong record
    monkeypatch.setattr(cli, "_hardware_reader", lambda config: (person, "simulated PN532"))
    monkeypatch.setattr(cli, "_monotonic_ms", clock)
    monkeypatch.setattr(cli, "_sleep", sleep)

    real_print = Ui.print

    def print_and_tell_the_person(self, text=""):
        person.hear(text)
        real_print(self, text)

    monkeypatch.setattr(Ui, "print", print_and_tell_the_person)
    report = tmp_path / "report.md"
    code = main(["--config", str(cfg), "nfc-test", "2", "--angles", "0,180", "--soak", "0", "--report", str(report)])
    assert code == 1  # one wrong tag out of two: below the 95 % target
    assert person.closed
    out = capsys.readouterr().out
    assert "first-attempt detection 1/2 (50%)" in out and str(report) in out
    text = report.read_text(encoding="utf-8")
    assert "| 2 | mj-beat-it | F0…0002 | ✓ 0.20 s | ✗ wrong tag |" in text and TAG not in text


def test_cli_refuses_records_without_tags(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"paths:\n  database: {tmp_path / 'records.db'}\n", encoding="utf-8")
    monkeypatch.setenv("NO_COLOR", "1")
    main(["--config", str(cfg), "seed", "--csv", str(CATALOG)])
    assert main(["--config", str(cfg), "nfc-test"]) == 1
    assert "enroll --all" in capsys.readouterr().err
    assert main(["--config", str(cfg), "nfc-test", "mj-beat-it"]) == 1
    assert "has no tag yet" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["--config", str(cfg), "nfc-test", "--angles", "0,0"])


def test_empty_only_runs_just_the_shelf_check(tmp_path, monkeypatch, capsys):
    clock = FakeClock()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"paths:\n  database: {tmp_path / 'records.db'}\n", encoding="utf-8")
    monkeypatch.setenv("NO_COLOR", "1")
    main(["--config", str(cfg), "seed", "--csv", str(CATALOG)])
    person = BenchPerson(clock, [])
    monkeypatch.setattr(cli, "_hardware_reader", lambda config: (person, "simulated PN532"))
    monkeypatch.setattr(cli, "_monotonic_ms", clock)
    monkeypatch.setattr(cli, "_sleep", lambda s: clock.advance(int(s * 1000)))
    report = tmp_path / "shelf.md"
    assert main(["--config", str(cfg), "nfc-test", "--empty-only", "--report", str(report)]) == 0
    assert "empty (shelf check) | 5:00 | none" in report.read_text(encoding="utf-8")
    assert main(["--config", str(cfg), "nfc-test", "--empty-only", "2"]) == 1
    assert "just the shelf check" in capsys.readouterr().err
