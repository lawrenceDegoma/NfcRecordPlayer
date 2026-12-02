"""``record-console`` command line: setup, enrollment, diagnostics and running."""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from . import __version__
from .catalog import CatalogError, export_catalog, parse_catalog_file
from .config import Config, ConfigError, load_config, resolve_config_path
from .db import Repository, RepositoryError, SeedConflict, schema_version
from .detector import DetectorSettings
from .models import Backend, InvalidUID, Record, format_uid, normalize_uid, redact_uid
from .telemetry import setup_logging
from .term import Style, banner, section, table

log = logging.getLogger("record_console.cli")

EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_INTERRUPTED = 0, 1, 2, 130
DEFAULT_CSV_LOCATIONS = (Path("records.csv"), Path("/opt/record-console/records.csv"))


class CliError(Exception):
    """A user-facing failure with a friendly message (exit code 1)."""


# --------------------------------------------------------------------------- helpers


class Ui:
    def __init__(self, style: Style, out=None, err=None, ask: Callable[[str], str] = input):
        self.s = style
        self.out = out or sys.stdout
        self.err = err or sys.stderr
        self._ask = ask

    def print(self, text: str = "") -> None:
        print(text, file=self.out, flush=True)

    def ok(self, text: str) -> None:
        self.print(f"  {self.s.ok()} {text}")

    def warn(self, text: str) -> None:
        self.print(f"  {self.s.warn()} {text}")

    def info(self, text: str) -> None:
        self.print(f"  {self.s.muted('·')} {text}")

    def error(self, text: str) -> None:
        print(f"  {self.s.bad()} {text}", file=self.err, flush=True)

    def confirm(self, question: str, *, assume_yes: bool = False) -> bool:
        if assume_yes:
            return True
        if not sys.stdin.isatty() and self._ask is input:
            raise CliError(f"{question} — re-run with --yes to confirm non-interactively")
        answer = self._ask(f"  {question} {self.s.muted('[y/N]')} ").strip().lower()
        return answer in ("y", "yes")


def _open_repo(config: Config, *, create: bool = False) -> Repository:
    try:
        return Repository.open(config.paths.database, create=create)
    except RepositoryError as exc:
        raise CliError(str(exc)) from None
    except OSError as exc:
        raise CliError(f"cannot open database {config.paths.database}: {exc.strerror or exc}") from None


def _find_csv(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    for candidate in DEFAULT_CSV_LOCATIONS:
        if candidate.is_file():
            return candidate
    raise CliError("records.csv not found — pass --csv PATH")


def _record_arg(repo: Repository, token: str) -> Record:
    record = repo.get_by_number(int(token)) if token.isdigit() else repo.get_by_slug(token)
    if record is None:
        raise CliError(f"no record {token!r} — see `record-console list` for slugs and numbers")
    return record


def _service_owns_reader() -> bool:
    from .diagnostics import service_active

    return service_active()


def _media_cell(record: Record, config: Config, s: Style) -> str:
    from .playback.base import MediaUnavailable
    from .playback.local import resolve_media_path

    media = record.media_ref()
    if media is None:
        return s("UNCONFIGURED_MEDIA", "amber")
    if media.backend is Backend.SPOTIFY:
        return s("spotify ", "green") + s(media.ref.removeprefix("spotify:track:")[:8] + "…", "grey")
    try:
        resolve_media_path(config.paths.media_root, media.ref)
    except MediaUnavailable:
        return s("missing ", "red") + media.ref
    return media.ref


# --------------------------------------------------------------------------- commands


def cmd_init_db(args, config: Config, ui: Ui) -> int:
    repo = _open_repo(config, create=True)
    try:
        version = schema_version(repo.conn)
    finally:
        repo.close()
    ui.ok(f"database ready at {config.paths.database} (schema v{version})")
    return EXIT_OK


def cmd_seed(args, config: Config, ui: Ui) -> int:
    path = _find_csv(args.csv)
    try:
        rows = parse_catalog_file(path)
    except CatalogError as exc:
        ui.error(f"{path} was rejected — nothing was written:")
        for problem in exc.problems:
            ui.print(f"      {problem}")
        return EXIT_FAIL
    repo = _open_repo(config, create=True)
    try:
        report = repo.seed(rows, dry_run=args.dry_run)
    except SeedConflict as exc:
        raise CliError(f"seed aborted, nothing was written: {exc}") from None
    finally:
        repo.close()
    s = ui.s
    title = f"Seeding {len(rows)} records from {path}" + (
        s("  (dry run — nothing saved)", "amber") if args.dry_run else ""
    )
    ui.print(section("Catalog", style=s))
    ui.print(f"  {title}")
    ui.ok(f"{len(report.inserted)} added · {len(report.updated)} updated · {len(report.unchanged)} unchanged")
    for item in report.filled:
        ui.info(f"filled blank {item} from the CSV")
    for item in report.kept:
        ui.warn(item)
    if report.extra_in_db:
        ui.warn(f"in the database but not in the CSV (left untouched): {', '.join(report.extra_in_db)}")
    return EXIT_OK


def cmd_list(args, config: Config, ui: Ui) -> int:
    repo = _open_repo(config)
    try:
        records = repo.list_records()
    finally:
        repo.close()
    if args.json:
        payload = [
            {
                **{k: v for k, v in dataclasses.asdict(r).items() if k != "tag_uid"},
                "tag_uid": r.tag_uid if args.uids else redact_uid(r.tag_uid) if r.tag_uid else None,
                "preferred_backend": r.preferred_backend.value,
            }
            for r in records
        ]
        ui.print(json.dumps(payload, indent=2, ensure_ascii=False))
        return EXIT_OK
    s = ui.s
    rows = []
    for r in records:
        tag = (
            (format_uid(r.tag_uid) if args.uids else redact_uid(r.tag_uid)) if r.tag_uid else s("not enrolled", "grey")
        )
        name = f"{r.artist} {s('—', 'grey')} {r.title}"
        if not r.enabled:
            name = s(f"{r.artist} — {r.title} (disabled)", "grey")
        rows.append([s(f"{r.number:02d}", "amber"), name, s(r.slug, "grey"), tag, _media_cell(r, config, s)])
    ui.print(section("Records", style=s, note=f"{len(records)} in the catalog"))
    ui.print(table(["#", "Song", "Slug", "Tag", "Music"], rows, style=s, max_widths=[None, 46, 30, None, 40]))
    tagged = sum(1 for r in records if r.tag_uid)
    configured = sum(1 for r in records if r.media_ref())
    ui.print()
    ui.info(f"{tagged}/{len(records)} tags enrolled · {configured}/{len(records)} with music configured")
    return EXIT_OK


def cmd_assign(args, config: Config, ui: Ui) -> int:
    try:
        uid = normalize_uid(args.uid)
    except InvalidUID as exc:
        raise CliError(f"invalid UID: {exc}") from None
    repo = _open_repo(config)
    try:
        record = _record_arg(repo, args.record)
        if not ui.confirm(f"Assign tag {format_uid(uid)} to {record.label}?", assume_yes=args.yes):
            ui.info("cancelled — nothing changed")
            return EXIT_OK
        repo.assign_tag(record.slug, uid, replace=args.replace)
    except RepositoryError as exc:
        raise CliError(str(exc)) from None
    finally:
        repo.close()
    ui.ok(f"{record.label} ← tag {format_uid(uid)}")
    return EXIT_OK


def cmd_unassign(args, config: Config, ui: Ui) -> int:
    repo = _open_repo(config)
    try:
        record = _record_arg(repo, args.record)
        if not record.tag_uid:
            ui.info(f"{record.label} has no tag")
            return EXIT_OK
        if not ui.confirm(f"Remove tag {redact_uid(record.tag_uid)} from {record.label}?", assume_yes=args.yes):
            ui.info("cancelled — nothing changed")
            return EXIT_OK
        repo.clear_tag(record.slug)
    finally:
        repo.close()
    ui.ok(f"{record.label}: tag removed")
    return EXIT_OK


def cmd_set_media(args, config: Config, ui: Ui) -> int:
    changes: dict[str, object] = {}
    if args.file is not None:
        changes["local_file"] = args.file
    if args.clear_file:
        changes["local_file"] = None
    if args.spotify_uri is not None:
        changes["spotify_uri"] = args.spotify_uri
    if args.clear_spotify:
        changes["spotify_uri"] = None
    if args.backend:
        changes["preferred_backend"] = Backend(args.backend)
    if not changes:
        raise CliError("nothing to change — pass --file, --spotify-uri, --backend or --clear-…")
    repo = _open_repo(config)
    try:
        record = _record_arg(repo, args.record)
        updated = repo.set_media(record.slug, **changes)  # type: ignore[arg-type]
    except ValueError as exc:
        raise CliError(str(exc)) from None
    except RepositoryError as exc:
        raise CliError(str(exc)) from None
    finally:
        repo.close()
    ui.ok(f"{updated.label}: {_media_cell(updated, config, ui.s)} (prefers {updated.preferred_backend.value})")
    return EXIT_OK


def cmd_validate_media(args, config: Config, ui: Ui) -> int:
    from .diagnostics import media_problems

    repo = _open_repo(config)
    try:
        records = repo.list_records()
    finally:
        repo.close()
    problems = {r.slug: why for r, why in media_problems(config, records)}  # type: ignore[attr-defined]
    ui.print(section("Media", style=ui.s, note=str(config.paths.media_root)))
    for r in records:
        media = r.media_ref()
        if media is None:
            ui.warn(f"{r.label}: UNCONFIGURED_MEDIA")
        elif r.slug in problems:
            ui.error(f"{r.label}: {problems[r.slug]}")
        else:
            ui.ok(f"{r.label}: {media.ref}")
    return EXIT_FAIL if problems else EXIT_OK


def _hardware_reader(config: Config):
    from .nfc import Pn532Reader, ReaderError

    if _service_owns_reader():
        raise CliError(
            "the record-console service is running and owns the NFC reader.\n"
            "      Stop it first:  sudo systemctl stop record-console"
        )
    reader = Pn532Reader(config.hardware.pins.nfc_cs)
    try:
        description = reader.open()
    except ReaderError as exc:
        raise CliError(str(exc)) from None
    return reader, description


def enroll_records(
    repo: Repository,
    records: list[Record],
    reader,
    config: Config,
    ui: Ui,
    *,
    assume_yes: bool,
    timeout_s: float = 120,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Guided enrollment shared by the CLI and tests: one stable tag per record."""
    from .nfc import wait_for_removal, wait_for_tag

    settings = DetectorSettings.from_config(config.nfc)
    nfc = config.nfc
    s = ui.s
    enrolled = 0
    for index, record in enumerate(records, 1):
        prefix = s(f"[{index}/{len(records)}]", "grey") if len(records) > 1 else ""
        ui.print(f"\n  {prefix} {s(record.label, 'cream', 'bold')}")
        ui.print(f"  {s('Place the record on the platter…', 'grey')}")
        while True:
            uid = wait_for_tag(
                reader,
                settings,
                timeout_s=timeout_s,
                poll_interval_ms=nfc.poll_interval_ms,
                read_timeout_ms=nfc.read_timeout_ms,
                sleep=sleep,
            )
            if uid is None:
                raise CliError("no tag detected — check the reader with `record-console diagnostics --probe-nfc`")
            owner = repo.get_by_uid(uid)
            if owner is not None and owner.slug == record.slug:
                ui.ok(f"already enrolled with tag {format_uid(uid)}")
                break
            if owner is not None:
                ui.error(f"tag {format_uid(uid)} already belongs to {owner.label} — use a different record")
            else:
                ui.print(f"  {s.ok('◉')} tag detected  {s(format_uid(uid), 'amber', 'bold')}")
                if ui.confirm(f"Assign it to {record.number:02d} · {record.title}?", assume_yes=assume_yes):
                    repo.assign_tag(record.slug, uid, replace=True)
                    ui.ok("saved")
                    enrolled += 1
                    break
                ui.info("not saved")
            ui.print(f"  {s('Remove it to try again…', 'grey')}")
            wait_for_removal(reader, settings, timeout_s=timeout_s, sleep=sleep)
        if index < len(records):
            ui.print(f"  {s('Take the record off for the next one…', 'grey')}")
            wait_for_removal(reader, settings, timeout_s=timeout_s, sleep=sleep)
    return enrolled


def cmd_enroll(args, config: Config, ui: Ui) -> int:
    repo = _open_repo(config)
    try:
        if args.all:
            records = [r for r in repo.list_records() if not r.tag_uid]
            if not records:
                ui.ok("every record already has a tag")
                return EXIT_OK
        elif args.record:
            records = [_record_arg(repo, args.record)]
        else:
            raise CliError("name a record (e.g. `enroll mj-beat-it`) or pass --all")
        reader, description = _hardware_reader(config)
        ui.print(banner("Tag enrollment", f"{description} · Ctrl-C to stop", style=ui.s))
        try:
            count = enroll_records(repo, records, reader, config, ui, assume_yes=args.yes)
        finally:
            reader.close()
    finally:
        repo.close()
    ui.print()
    ui.ok(f"{count} tag(s) enrolled")
    return EXIT_OK


def cmd_scan(args, config: Config, ui: Ui) -> int:
    from .detector import TagDetector
    from .models import RecordPlaced, RecordRemoved

    repo = _open_repo(config)
    reader, description = _hardware_reader(config)
    detector = TagDetector(DetectorSettings.from_config(config.nfc))
    s = ui.s
    ui.print(banner("Live scan", f"{description} · Ctrl-C to stop", style=s))
    start = time.monotonic()
    try:
        while args.seconds is None or time.monotonic() - start < args.seconds:
            uid = reader.read_uid(config.nfc.read_timeout_ms / 1000)
            now = time.monotonic_ns() // 1_000_000
            for event in detector.observe(now, uid):
                stamp = s.muted(f"{time.monotonic() - start:6.2f}s")
                if isinstance(event, RecordPlaced):
                    record = repo.get_by_uid(event.uid)
                    what = record.label if record else s("not enrolled", "amber")
                    ui.print(f"  {stamp}  {s('◉', 'green')} {format_uid(event.uid)}  {what}")
                elif isinstance(event, RecordRemoved):
                    ui.print(f"  {stamp}  {s('○', 'grey')} removed")
            time.sleep(config.nfc.poll_interval_ms / 1000)
    finally:
        reader.close()
        repo.close()
    return EXIT_OK


def _monotonic_ms() -> int:
    return time.monotonic_ns() // 1_000_000


def _wall_now() -> datetime:
    return datetime.now().astimezone()


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


@dataclasses.dataclass
class NfcTestRun:
    """Results so far. Filled in as the test goes, so an interrupted run still reports."""

    trials: list = dataclasses.field(default_factory=list)
    stationary: list = dataclasses.field(default_factory=list)


class _Bench:
    """Polls the reader at the configured cadence for the reliability test."""

    def __init__(self, reader, config: Config, clock_ms: Callable[[], int], sleep: Callable[[float], None]):
        self.reader = reader
        self.nfc = config.nfc
        self.settings = DetectorSettings.from_config(config.nfc)
        self.clock_ms = clock_ms
        self.sleep = sleep

    def poll(self) -> tuple[int, str | None]:
        from .nfc import ReaderError

        try:
            uid = self.reader.read_uid(self.nfc.read_timeout_ms / 1000)
        except ReaderError as exc:
            raise CliError(f"the reader stopped answering: {exc}") from None
        return self.clock_ms(), uid

    def pause(self) -> None:
        self.sleep(self.nfc.poll_interval_ms / 1000)

    def ensure_empty(self, ui: Ui, prompt: str, *, timeout_s: float = 300) -> None:
        """Wait until nothing has been read for the removal grace, prompting if needed."""
        _, uid = self.poll()
        if uid is not None:
            ui.print(f"  {ui.s(prompt, 'grey')}")
        last_seen = self.clock_ms()
        deadline = last_seen + int(timeout_s * 1000)
        while True:
            now, uid = self.poll()
            if uid is not None:
                last_seen = now
            elif now - last_seen >= self.settings.removal_grace_ms:
                return
            if now >= deadline:
                raise CliError("the platter never cleared. Is a tag lying near the reader?")
            self.pause()


def run_nfc_test(
    reader,
    records: list[Record],
    angles: list[int],
    config: Config,
    ui: Ui,
    run: NfcTestRun,
    *,
    soak_ms: int,
    empty_ms: int = 0,
    targets=None,
    clock_ms: Callable[[], int] = _monotonic_ms,
    sleep: Callable[[float], None] = time.sleep,
    wall: Callable[[], datetime] = _wall_now,
) -> NfcTestRun:
    """Guided reliability test shared by the CLI and tests. Appends results to ``run``."""
    from .reliability import (
        Outcome,
        PlacementTrial,
        StationaryCheck,
        StationaryEntry,
        Targets,
        TrialEntry,
    )

    targets = targets or Targets()
    bench = _Bench(reader, config, clock_ms, sleep)
    s = ui.s

    def stationary(expected: str | None, duration_ms: int) -> StationaryCheck:
        start = clock_ms()
        check = StationaryCheck(expected, bench.settings, start, duration_ms)
        next_report = start + 60_000
        while check.result is None:
            now, uid = bench.poll()
            check.observe(now, uid)
            if check.result is None and now >= next_report:
                next_report += 60_000
                changes = check.elapsed_changes
                status = s.ok("no changes") if not changes else s.bad(f"{changes} change{'s' * (changes > 1)}")
                rate = f" · {check.stats(now).read_rate:.0%} reads" if expected else ""
                ui.print(f"    {s.muted(_mmss(now - start) + ' / ' + _mmss(duration_ms))}  {status}{rate}")
            bench.pause()
        return check

    if empty_ms:
        ui.print(f"\n  {s('Empty platter', 'cream', 'bold')}  {s.muted('(shelf false-start check)')}")
        bench.ensure_empty(ui, "Clear the platter and put every record on the shelf…")
        ui.print(f"  {s.muted(f'Leave everything alone for {_mmss(empty_ms)}…')}")
        at = wall().strftime("%H:%M:%S")
        result = stationary(None, empty_ms).result
        run.stationary.append(StationaryEntry(None, None, at, result))
        _print_stationary(ui, result)

    for index, record in enumerate(records, 1):
        prefix = s(f"[{index}/{len(records)}]", "grey") if len(records) > 1 else ""
        ui.print(f"\n  {prefix} {s(record.label, 'cream', 'bold')}")
        for angle in angles:
            bench.ensure_empty(ui, f"Lift the record off and turn it to {angle}°…")
            ui.print(f"  {s.muted(f'Mount it at {angle}°…')}")
            at = wall().strftime("%H:%M:%S")
            trial = PlacementTrial(record.tag_uid, bench.settings, targets, clock_ms())
            result = None
            while result is None:
                now, uid = bench.poll()
                result = trial.observe(now, uid)
                if result is None:
                    bench.pause()
            run.trials.append(TrialEntry(record.number, record.slug, record.tag_uid, angle, at, result))
            mark = s.ok() if result.passed else s.bad()
            detect = f"{result.detect_ms / 1000:.2f} s" if result.detect_ms is not None else ""
            held = f" · {result.held.read_rate:.0%} reads while held" if result.held else ""
            word = "" if result.outcome is Outcome.PASS else s(result.outcome.value, "red") + " "
            detail = f" · {result.detail}" if result.detail and not result.passed else ""
            ui.print(f"    {mark} {angle:>3}°  {word}{detect}{s.muted(held + detail)}")
        if soak_ms:
            prompt = f"Leave it mounted and don't touch the console for {_mmss(soak_ms)}…"
            ui.print(f"  {s.muted(prompt)}")
            at = wall().strftime("%H:%M:%S")
            result = stationary(record.tag_uid, soak_ms).result
            run.stationary.append(StationaryEntry(record.number, record.slug, at, result))
            _print_stationary(ui, result)
    return run


def _print_stationary(ui: Ui, result) -> None:
    s = ui.s
    if result.passed:
        ui.print(f"    {s.ok()} no changes in {_mmss(result.duration_ms)}")
    else:
        ui.print(f"    {s.bad()} {len(result.changes)} change(s): {'; '.join(result.changes)}")


def _mmss(ms: int) -> str:
    total = max(0, ms) // 1000
    return f"{total // 60}:{total % 60:02d}"


def _parse_angles(text: str) -> list[int]:
    try:
        angles = [int(part) for part in text.split(",") if part.strip()]
    except ValueError:
        raise argparse.ArgumentTypeError("angles are whole degrees, e.g. 0,90,180,270") from None
    if not angles or any(not 0 <= a < 360 for a in angles) or len(set(angles)) != len(angles):
        raise argparse.ArgumentTypeError("give distinct angles from 0 to 359, e.g. 0,90,180,270")
    return angles


def cmd_nfc_test(args, config: Config, ui: Ui) -> int:
    from .reliability import Targets, render_markdown, summarize

    targets = Targets()
    soak_ms = int(args.soak * 1000)
    empty_s = args.empty if args.empty is not None else (targets.stationary_ms / 1000 if args.empty_only else 0)
    empty_ms = int(empty_s * 1000)
    if soak_ms < 0 or empty_ms < 0:
        raise CliError("durations can't be negative")
    if args.empty_only and (args.records or not empty_ms):
        raise CliError("--empty-only runs just the shelf check: give no records and a duration above 0")
    repo = _open_repo(config)
    try:
        if args.records:
            records = [_record_arg(repo, token) for token in args.records]
            missing = [r for r in records if not r.tag_uid]
            if missing:
                raise CliError(
                    f"{missing[0].label} has no tag yet. Enroll it first: record-console enroll {missing[0].slug}"
                )
        elif args.empty_only:
            records = []
        else:
            records = [r for r in repo.list_records() if r.tag_uid]
            if not records:
                raise CliError("no records have tags yet. Run `record-console enroll --all` first")
    finally:
        repo.close()

    started = _wall_now()
    report = (
        Path(args.report)
        if args.report
        else (config.paths.database.parent / "reports" / f"nfc-test-{started:%Y%m%d-%H%M%S}.md")
    )
    reader, description = _hardware_reader(config)
    plan = []
    if empty_ms:
        plan.append(f"empty platter {_mmss(empty_ms)}")
    if records:
        plan.append(f"{len(records)} record(s) × {len(args.angles)} angle(s)")
        if soak_ms:
            plan.append(f"{_mmss(soak_ms)} stationary each")
    estimate_s = empty_ms / 1000 + len(records) * (len(args.angles) * 15 + soak_ms / 1000)
    ui.print(banner("NFC reliability test", f"{description} · Ctrl-C stops and saves", style=ui.s))
    ui.info(f"{' · '.join(plan)} · about {max(1, round(estimate_s / 60))} min")
    ui.info("Detect time starts at the reader's first read, so take your time mounting.")

    run = NfcTestRun()
    interrupted = True
    try:
        run_nfc_test(
            reader,
            records,
            args.angles,
            config,
            ui,
            run,
            soak_ms=soak_ms,
            empty_ms=empty_ms,
            targets=targets,
            clock_ms=_monotonic_ms,
            sleep=_sleep,
            wall=_wall_now,
        )
        interrupted = False
    finally:
        reader.close()
        if run.trials or run.stationary:
            text = render_markdown(
                meta={
                    "Build": f"record-console {__version__}",
                    "Reader": description,
                    "Started": f"{started:%Y-%m-%d %H:%M:%S %Z}".strip(),
                    "Finished": f"{_wall_now():%Y-%m-%d %H:%M:%S %Z}".strip(),
                    "Plan": " · ".join(plan),
                },
                records=[(r.number, r.slug, r.tag_uid) for r in records],
                angles=args.angles,
                trials=run.trials,
                stationary=run.stationary,
                settings=DetectorSettings.from_config(config.nfc),
                poll_interval_ms=config.nfc.poll_interval_ms,
                targets=targets,
                interrupted=interrupted,
            )
            try:
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text(text, encoding="utf-8")
            except OSError as exc:
                ui.error(f"couldn't save the report to {report}: {exc.strerror or exc}")
                report = None
            else:
                if interrupted:
                    ui.print()
                    ui.info(f"partial report saved to {report}")

    summary = summarize(run.trials, run.stationary, targets)
    _print_nfc_summary(ui, records, args.angles, run, summary, targets, config)
    if report is not None:
        ui.info(f"report: {report}")
    shelf_only_ok = summary.trials == 0 and summary.stationary_ok
    return EXIT_OK if shelf_only_ok or summary.meets_targets else EXIT_FAIL


def _print_nfc_summary(ui: Ui, records, angles, run: NfcTestRun, summary, targets, config: Config) -> None:
    from .reliability import cell, gap_warning, stationary_cell

    s = ui.s
    if records:
        by_cell = {(t.slug, t.angle): t.result for t in run.trials}
        soak = {e.slug: e.result for e in run.stationary if e.slug is not None}
        rows = [
            [
                f"{r.number:02d}",
                r.slug,
                *(cell(by_cell.get((r.slug, a))) for a in angles),
                stationary_cell(soak.get(r.slug)),
            ]
            for r in records
        ]
        ui.print(section("Results", style=s))
        ui.print(table(["#", "Record", *(f"{a}°" for a in angles), "Stationary"], rows, style=s))
        ui.print()
    if summary.trials:
        mark = s.ok() if summary.detection_ok else s.bad()
        target = f"target ≥ {targets.first_attempt_rate:.0%} within {targets.detect_within_ms / 1000:g} s"
        ui.print(
            f"  {mark} first-attempt detection {summary.passes}/{summary.trials} ({summary.rate:.0%})  {s.muted(target)}"
        )
    if summary.stationary:
        mark = s.ok() if summary.stationary_ok else s.bad()
        ui.print(f"  {mark} stationary: {summary.spurious_changes} spurious change(s)")
    warning = gap_warning(summary, DetectorSettings.from_config(config.nfc), targets)
    if warning:
        ui.warn(warning)


def cmd_diagnostics(args, config: Config, ui: Ui) -> int:
    from .diagnostics import Status, run_all

    s = ui.s
    checks = run_all(config, probe_nfc=args.probe_nfc)
    icons = {
        Status.OK: s.ok("✓"),
        Status.WARN: s.warn("!"),
        Status.FAIL: s.bad("✗"),
        Status.INFO: s.muted("·"),
        Status.SKIP: s.muted("–"),
    }
    ui.print(
        banner("Record Console diagnostics", f"v{__version__} · config {config.source or 'built-in defaults'}", style=s)
    )
    width = max(len(c.name) for c in checks)
    for c in checks:
        detail = s.muted(c.detail) if c.status in (Status.SKIP, Status.INFO) else c.detail
        ui.print(f"  {icons[c.status]} {s(c.name.ljust(width), 'bold')}  {detail}")
    failures = [c for c in checks if c.status is Status.FAIL]
    ui.print()
    if failures:
        ui.error(f"{len(failures)} problem(s) need attention")
        return EXIT_FAIL
    ui.ok("no blocking problems")
    return EXIT_OK


def cmd_speaker_test(args, config: Config, ui: Ui) -> int:
    from .playback.local import build_mpv_argv
    from .tones import write_chime

    mpv = config.playback.local.mpv_path
    if shutil.which(mpv) is None:
        raise CliError("mpv is not installed (sudo apt install mpv)")
    channels = ["left", "right"] if args.channel == "both" else [args.channel]
    s = ui.s
    ui.print(banner("Speaker test", f"device {config.playback.local.audio_device}", style=s))
    with tempfile.TemporaryDirectory(prefix="rc-tone-") as tmp:
        for channel in channels:
            wav = write_chime(Path(tmp) / f"{channel}.wav", channel)  # type: ignore[arg-type]
            ui.print(
                f"  ♪ chime on the {s(channel.upper(), 'amber', 'bold')} channel — it should come from the {channel} speaker only"
            )
            argv = [
                a
                for a in build_mpv_argv(config.playback.local, Path(tmp) / "unused.sock", args.volume)
                if not a.startswith(("--input-ipc-server", "--idle"))
            ]
            result = subprocess.run([*argv, str(wav)], capture_output=True, text=True, timeout=30, check=False)  # noqa: S603
            if result.returncode != 0:
                raise CliError(
                    f"mpv failed (exit {result.returncode}); is the service holding the device? {result.stderr.strip()[:200]}"
                )
            time.sleep(0.4)
    ui.ok("done — if the sides were swapped, swap the L/R speaker leads at the amplifier (never to ground)")
    return EXIT_OK


def cmd_led_demo(args, config: Config, ui: Ui) -> int:
    from .indicators import GpioLed, LedAnimator
    from .state_machine import LedPattern

    animator = LedAnimator(GpioLed(config.hardware.pins.led, config.led), config.led)
    try:
        for pattern in (
            LedPattern.BOOTING,
            LedPattern.READY,
            LedPattern.PLAYING,
            LedPattern.PAUSED,
            LedPattern.ATTENTION,
            LedPattern.FAULT,
            LedPattern.HOLD,
            LedPattern.SHUTDOWN,
        ):
            ui.print(f"  {ui.s('●', 'amber')} {pattern.value}")
            animator.show(pattern)
            time.sleep(args.seconds)
    finally:
        animator.close()
    return EXIT_OK


def cmd_export(args, config: Config, ui: Ui) -> int:
    repo = _open_repo(config)
    try:
        text = export_catalog(repo.list_records())
    finally:
        repo.close()
    if args.csv:
        Path(args.csv).write_text(text, encoding="utf-8")
        ui.ok(f"wrote {args.csv} (contains full tag UIDs — keep it with your backups)")
    else:
        sys.stdout.write(text)
    return EXIT_OK


def cmd_run(args, config: Config, ui: Ui) -> int:
    if args.simulate:
        from .simulator import Simulator, run_demo, run_interactive

        csv_path = _find_csv(args.csv)
        try:
            sim = Simulator(config, csv_path, style=ui.s)
        except CatalogError as exc:
            raise CliError(f"{csv_path}: {exc.problems[0]}") from None
        return run_demo(sim) if args.demo else run_interactive(sim)

    from .app import build_console

    console = build_console(config, simulate=False)
    return console.run()


def cmd_version(args, config: Config, ui: Ui) -> int:
    ui.print(f"record-console {__version__}")
    return EXIT_OK


# --------------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="record-console",
        description="Firmware and tools for the upright NFC record console.",
    )
    p.add_argument("--config", help="config file (default: $RECORD_CONSOLE_CONFIG, /etc/record-console/config.yaml)")
    p.add_argument("--db", help="override paths.database")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = p.add_subparsers(dest="command", metavar="<command>", required=True)

    def add(name: str, fn, help_text: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_text, description=help_text)
        sp.set_defaults(fn=fn)
        return sp

    add("init-db", cmd_init_db, "create or migrate the database")
    sp = add("seed", cmd_seed, "import records.csv (idempotent; never overwrites enrolled tags or media)")
    sp.add_argument("--csv", help="catalog file (default: ./records.csv)")
    sp.add_argument("--dry-run", action="store_true", help="validate and show changes without saving")

    sp = add("list", cmd_list, "show every record, its tag and its music")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--uids", action="store_true", help="show full tag UIDs")

    sp = add("enroll", cmd_enroll, "register a record's NFC tag by placing it on the reader")
    sp.add_argument("record", nargs="?", help="slug or number, e.g. mj-beat-it or 2")
    sp.add_argument("--all", action="store_true", help="walk through every record without a tag")
    sp.add_argument("--yes", action="store_true", help="don't ask for confirmation")

    sp = add("assign", cmd_assign, "attach a known tag UID to a record (e.g. read with a phone)")
    sp.add_argument("record")
    sp.add_argument("uid", help="hex bytes, e.g. 04:A2:2B:7F:1C:68:80")
    sp.add_argument("--replace", action="store_true", help="replace the record's existing tag")
    sp.add_argument("--yes", action="store_true")

    sp = add("unassign", cmd_unassign, "remove a record's tag")
    sp.add_argument("record")
    sp.add_argument("--yes", action="store_true")

    sp = add("set-media", cmd_set_media, "set what a record plays")
    sp.add_argument("record")
    sp.add_argument("--file", help="audio file relative to the media folder")
    sp.add_argument("--clear-file", action="store_true")
    sp.add_argument("--spotify-uri", help="spotify:track:… (optional Spotify mode)")
    sp.add_argument("--clear-spotify", action="store_true")
    sp.add_argument("--backend", choices=[b.value for b in Backend])

    add("validate-media", cmd_validate_media, "check every configured audio file exists and is safe")
    sp = add("scan", cmd_scan, "show tags as they are placed (hardware)")
    sp.add_argument("--seconds", type=float)
    sp = add("nfc-test", cmd_nfc_test, "measure detection time and stability for each record (hardware)")
    sp.add_argument("records", nargs="*", help="slugs or numbers (default: every enrolled record)")
    sp.add_argument(
        "--angles", type=_parse_angles, default=[0, 90, 180, 270], help="comma-separated (default: 0,90,180,270)"
    )
    sp.add_argument("--soak", type=float, default=300, help="stationary seconds per record (default 300; 0 skips)")
    sp.add_argument("--empty", type=float, metavar="SECONDS", help="first check the empty platter for this long")
    sp.add_argument("--empty-only", action="store_true", help="only the empty-platter (shelf) check; 300 s by default")
    sp.add_argument("--report", help="where to save the Markdown report (default: next to the database)")
    sp = add("diagnostics", cmd_diagnostics, "check power, audio, SPI, database and more")
    sp.add_argument("--probe-nfc", action="store_true", help="also talk to the PN532 (service must be stopped)")
    sp = add("speaker-test", cmd_speaker_test, "play a generated chime on the left, then the right speaker")
    sp.add_argument("--channel", choices=["left", "right", "both"], default="both")
    sp.add_argument("--volume", type=int, default=40)
    sp = add("led-demo", cmd_led_demo, "cycle through every LED pattern (hardware)")
    sp.add_argument("--seconds", type=float, default=4.0)
    sp = add("export", cmd_export, "back up the catalog (with tag UIDs) as CSV")
    sp.add_argument("--csv", help="write to this file instead of stdout")

    sp = add("run", cmd_run, "run the console")
    mode = sp.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true", help="fake hardware, interactive console")
    mode.add_argument("--hardware", action="store_true", help="real PN532, GPIO and audio")
    sp.add_argument("--demo", action="store_true", help="with --simulate: narrated tour of every behaviour")
    sp.add_argument("--csv", help="with --simulate: catalog to load (default: ./records.csv)")

    add("version", cmd_version, "print the version")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ui = Ui(Style())
    try:
        config = load_config(resolve_config_path(args.config))
    except ConfigError as exc:
        ui.error(f"configuration error: {exc}")
        return EXIT_USAGE
    if args.db:
        config = dataclasses.replace(config, paths=dataclasses.replace(config.paths, database=Path(args.db)))
    running_service = args.command == "run" and args.hardware
    simulating = args.command == "run" and args.simulate
    # The simulator's timeline *is* the UI; only real errors should interrupt it.
    default_level = config.logging.level if running_service else "ERROR" if simulating else "WARNING"
    setup_logging(config.logging, level_override="DEBUG" if args.verbose else default_level)
    try:
        return args.fn(args, config, ui)
    except CliError as exc:
        ui.error(str(exc))
        return EXIT_FAIL
    except KeyboardInterrupt:
        ui.print()
        ui.info("interrupted")
        return EXIT_INTERRUPTED


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
