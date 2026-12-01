"""CLI flows: init, seed (dry run, idempotent, malformed), list, assign, media, enroll."""

from __future__ import annotations

import io
import json

import pytest

from record_console.catalog import parse_catalog
from record_console.cli import Ui, enroll_records, main
from record_console.config import load_config
from record_console.db import Repository
from record_console.nfc import FakeNFCReader
from record_console.term import Style
from support import CATALOG

REAL_LOOKING_UID = "04:A2:2B:7F:1C:68:80"  # format example only; tests never touch hardware


@pytest.fixture
def env(tmp_path, monkeypatch):
    media = tmp_path / "music"
    media.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"paths:\n  database: {tmp_path / 'records.db'}\n  media_root: {media}\n", encoding="utf-8")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("RECORD_CONSOLE_CONFIG", raising=False)

    def run(*args: str) -> int:
        return main(["--config", str(cfg), *args])

    run.tmp = tmp_path  # type: ignore[attr-defined]
    run.media = media  # type: ignore[attr-defined]
    run.config = cfg  # type: ignore[attr-defined]
    return run


def test_init_seed_list_round_trip(env, capsys):
    assert env("init-db") == 0
    assert env("seed", "--csv", str(CATALOG), "--dry-run") == 0
    assert "dry run" in capsys.readouterr().out
    assert env("list", "--json") == 0
    assert json.loads(capsys.readouterr().out) == []  # dry run saved nothing
    assert env("seed", "--csv", str(CATALOG)) == 0
    assert "14 added" in capsys.readouterr().out
    assert env("seed", "--csv", str(CATALOG)) == 0
    assert "0 added · 0 updated · 14 unchanged" in capsys.readouterr().out
    assert env("list") == 0
    out = capsys.readouterr().out
    assert "Jhené Aiko" in out and "UNCONFIGURED_MEDIA" in out and "0/14 tags enrolled" in out


def test_malformed_csv_is_rejected_and_nothing_is_written(env, capsys):
    bad = env.tmp / "bad.csv"
    bad.write_text(CATALOG.read_text(encoding="utf-8").replace("mj-beat-it", "Beat It!"), encoding="utf-8")
    assert env("seed", "--csv", str(bad)) == 1
    captured = capsys.readouterr()
    assert "line 3: slug" in captured.out and "nothing was written" in captured.err
    assert not (env.tmp / "records.db").exists()  # rejected before the database was touched


def test_bad_config_exits_with_usage_error(env, capsys):
    env.config.write_text("nfc:\n  stable_reads: lots\n", encoding="utf-8")
    assert env("list") == 2
    assert "nfc.stable_reads" in capsys.readouterr().err


def test_assign_duplicate_and_unassign(env, capsys):
    env("seed", "--csv", str(CATALOG))
    assert env("assign", "mj-beat-it", REAL_LOOKING_UID, "--yes") == 0
    assert env("assign", "7", "04a22b7f1c6880", "--yes") == 1  # same tag, other record
    assert "already assigned" in capsys.readouterr().err
    assert env("list", "--json") == 0
    records = json.loads(capsys.readouterr().out)
    assert records[1]["tag_uid"] == "04…6880"  # redacted by default
    assert env("list", "--json", "--uids") == 0
    assert json.loads(capsys.readouterr().out)[1]["tag_uid"] == "04A22B7F1C6880"
    assert env("unassign", "mj-beat-it", "--yes") == 0
    assert env("assign", "mj-beat-it", "nope", "--yes") == 1


def test_set_media_and_validate(env, capsys):
    env("seed", "--csv", str(CATALOG))
    assert env("set-media", "mj-beat-it", "--file", "../escape.mp3") == 1
    assert env("set-media", "mj-beat-it", "--file", "Michael Jackson/Beat It.flac") == 0
    assert env("validate-media") == 1  # file not there yet
    (env.media / "Michael Jackson").mkdir()
    (env.media / "Michael Jackson" / "Beat It.flac").write_bytes(b"fLaC")
    capsys.readouterr()
    env("validate-media")
    out = capsys.readouterr().out
    assert "Beat It.flac" in out and "UNCONFIGURED_MEDIA" in out


def test_export_round_trips_through_the_parser(env, capsys):
    env("seed", "--csv", str(CATALOG))
    env("assign", "2", REAL_LOOKING_UID, "--yes")
    capsys.readouterr()
    assert env("export") == 0
    rows = parse_catalog(capsys.readouterr().out)
    assert len(rows) == 14 and rows[1].tag_uid == "04A22B7F1C6880"


def test_unknown_record_is_a_friendly_error(env, capsys):
    env("seed", "--csv", str(CATALOG))
    assert env("assign", "not-a-song", REAL_LOOKING_UID, "--yes") == 1
    assert "no record" in capsys.readouterr().err


# ------------------------------------------------------------------ enrollment


class ScriptedReader(FakeNFCReader):
    """Presents each tag in turn: absent for a few polls, present, then lifted."""

    def __init__(self, tags: list[str]):
        super().__init__()
        self.timeline: list[str | None] = []
        for tag in tags:
            self.timeline += [None] * 3 + [tag] * 6 + [None] * 10

    def read_uid(self, timeout_s: float):
        self.reads += 1
        return self.timeline.pop(0) if self.timeline else None


def test_guided_enrollment_assigns_each_record_and_refuses_duplicates(tmp_path):
    config = load_config(None)
    repo = Repository.open(":memory:")
    repo.seed(parse_catalog(CATALOG.read_text(encoding="utf-8")))
    records = repo.list_records()[:2]
    # Second record first shows the *same* tag (rejected), then a fresh one.
    reader = ScriptedReader(["04AAAAAAAAAA01", "04AAAAAAAAAA01", "04AAAAAAAAAA02"])
    clock = {"t": 0}

    def sleep(seconds: float) -> None:
        clock["t"] += int(seconds * 1000)

    import record_console.nfc as nfc

    original = nfc.wait_for_tag.__kwdefaults__["clock_ms"], nfc.wait_for_removal.__kwdefaults__["clock_ms"]
    nfc.wait_for_tag.__kwdefaults__["clock_ms"] = lambda: clock["t"]
    nfc.wait_for_removal.__kwdefaults__["clock_ms"] = lambda: clock["t"]
    out = io.StringIO()
    try:
        count = enroll_records(
            repo, records, reader, config, Ui(Style(False), out=out, err=out), assume_yes=True, sleep=sleep
        )
    finally:
        nfc.wait_for_tag.__kwdefaults__["clock_ms"], nfc.wait_for_removal.__kwdefaults__["clock_ms"] = original
    assert count == 2
    assert repo.get_by_slug(records[0].slug).tag_uid == "04AAAAAAAAAA01"
    assert repo.get_by_slug(records[1].slug).tag_uid == "04AAAAAAAAAA02"
    assert "already belongs to" in out.getvalue()
