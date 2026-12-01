"""SQLite schema, seeding idempotency and tag ownership rules."""

from __future__ import annotations

import sqlite3

import pytest

from record_console.catalog import parse_catalog
from record_console.db import DuplicateTag, Repository, SeedConflict, UnknownRecord, schema_version
from record_console.models import Backend, InvalidUID, normalize_uid
from support import CATALOG

EXPECTED_SLUGS = [
    "mj-you-rock-my-world",
    "mj-beat-it",
    "mj-smooth-criminal",
    "mj-the-way-you-make-me-feel",
    "mj-love-never-felt-so-good",
    "weeknd-as-you-are",
    "styles-golden",
    "grande-no-tears-left-to-cry",
    "ocean-pink-and-white",
    "aiko-while-were-young",
    "onedirection-what-a-feeling",
    "grande-everytime",
    "styles-cherry",
    "khalid-8teen",
]


def test_seed_creates_exactly_the_14_canonical_records(repo):
    records = repo.list_records()
    assert [r.slug for r in records] == EXPECTED_SLUGS
    assert [r.number for r in records] == list(range(1, 15))
    assert records[9].artist == "Jhené Aiko" and records[9].title == "While We're Young"
    assert records[8].title == "Pink + White"
    # The canonical CSV ships with no tags or media: nothing invented.
    assert all(r.tag_uid is None and r.local_file is None and r.spotify_uri is None for r in records)
    assert all(r.preferred_backend is Backend.LOCAL for r in records)


def test_reseed_is_idempotent_and_never_overwrites_owner_data(repo, catalog_rows):
    repo.assign_tag("mj-beat-it", "04:a2:2b:7f:1c:68:80")
    repo.set_media("mj-beat-it", local_file="michael-jackson/beat-it.flac", preferred_backend=Backend.LOCAL)
    before = repo.get_by_slug("mj-beat-it")
    report = repo.seed(catalog_rows)
    assert report.inserted == [] and report.updated == []
    assert len(report.unchanged) == 14
    assert repo.get_by_slug("mj-beat-it") == before
    assert len(repo.list_records()) == 14


def test_reseed_fills_blanks_but_reports_conflicts(repo):
    repo.assign_tag("mj-beat-it", "04A22B7F1C6880")
    text = CATALOG.read_text(encoding="utf-8").replace(
        "2,mj-beat-it,Michael Jackson,Beat It,,local,,",
        "2,mj-beat-it,Michael Jackson,Beat It,04FFFFFFFFFFFF,local,beat-it.mp3,",
    )
    report = repo.seed(parse_catalog(text))
    record = repo.get_by_slug("mj-beat-it")
    assert record.tag_uid == "04A22B7F1C6880"  # kept
    assert record.local_file == "beat-it.mp3"  # filled
    assert any("tag_uid" in k for k in report.kept)
    assert report.filled == ["mj-beat-it: local_file"]


def test_dry_run_changes_nothing(catalog_rows):
    r = Repository.open(":memory:")
    report = r.seed(catalog_rows, dry_run=True)
    assert len(report.inserted) == 14 and report.dry_run
    assert r.list_records() == []
    r.close()


def test_catalog_reordering_does_not_trip_unique_numbers(repo):
    text = CATALOG.read_text(encoding="utf-8")
    text = text.replace("1,mj-you-rock-my-world", "TMP").replace("2,mj-beat-it", "1,mj-beat-it")
    text = text.replace("TMP", "2,mj-you-rock-my-world")
    repo.seed(parse_catalog(text))
    assert repo.get_by_number(1).slug == "mj-beat-it"
    assert repo.get_by_number(2).slug == "mj-you-rock-my-world"


def test_records_not_in_the_csv_are_reported_not_deleted(repo):
    rows = parse_catalog(CATALOG.read_text(encoding="utf-8").replace("14,khalid-8teen,Khalid,8TEEN,,local,,\n", ""))
    report = repo.seed(rows)
    assert report.extra_in_db == ["khalid-8teen"]
    assert repo.get_by_slug("khalid-8teen") is not None


# ------------------------------------------------------------------ UIDs


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("04:a2:2b:7f:1c:68:80", "04A22B7F1C6880"),
        ("04-A2-2B-7F-1C-68-80", "04A22B7F1C6880"),
        (" 04 a2 2b 7f 1c 68 80 ", "04A22B7F1C6880"),
        ("00000000000001", "00000000000001"),  # leading zero bytes preserved
        (b"\x00\x04\xa2\x2b", "0004A22B"),
        (bytearray(b"\x04\xa2\x2b\x7f\x1c\x68\x80"), "04A22B7F1C6880"),
    ],
)
def test_uid_normalization(raw, expected):
    assert normalize_uid(raw) == expected


@pytest.mark.parametrize("raw", ["", "04A", "04A22B7F1C68", "ZZ:00:00:00", "04A22B7F1C688012", "0x04A22B7F"])
def test_uid_normalization_rejects_bad_values(raw):
    with pytest.raises(InvalidUID):
        normalize_uid(raw)


def test_uid_is_never_treated_as_an_integer():
    # Integer conversion would drop the leading zero bytes and change the identity.
    assert normalize_uid(b"\x00\x00\x00\x01") == "00000001"
    assert normalize_uid("00:00:00:01") != format(int("00000001", 16), "X")
    assert normalize_uid("0000000004A22B") == "0000000004A22B"  # 7 bytes, two leading zeros


def test_duplicate_tags_are_rejected(repo):
    repo.assign_tag("mj-beat-it", "04A22B7F1C6880")
    with pytest.raises(DuplicateTag):
        repo.assign_tag("styles-golden", "04:a2:2b:7f:1c:68:80")
    # The database enforces it too, even if the repository were bypassed.
    with pytest.raises(sqlite3.IntegrityError):
        repo.conn.execute("UPDATE records SET tag_uid = '04A22B7F1C6880' WHERE slug = 'styles-golden'")


def test_replacing_a_records_tag_requires_replace(repo):
    repo.assign_tag("mj-beat-it", "04A22B7F1C6880")
    with pytest.raises(DuplicateTag):
        repo.assign_tag("mj-beat-it", "04000000000099")
    assert repo.assign_tag("mj-beat-it", "04000000000099", replace=True).tag_uid == "04000000000099"


def test_unknown_slug_is_rejected(repo):
    with pytest.raises(UnknownRecord):
        repo.assign_tag("not-a-song", "04A22B7F1C6880")


def test_seed_rejects_a_tag_owned_by_another_record(repo):
    repo.assign_tag("styles-golden", "04A22B7F1C6880")
    text = CATALOG.read_text(encoding="utf-8").replace(
        "2,mj-beat-it,Michael Jackson,Beat It,,", "2,mj-beat-it,Michael Jackson,Beat It,04A22B7F1C6880,"
    )
    with pytest.raises(SeedConflict):
        repo.seed(parse_catalog(text))
    assert repo.get_by_slug("mj-beat-it").tag_uid is None  # rolled back


def test_schema_constraints_reject_malformed_values(repo):
    with pytest.raises(sqlite3.IntegrityError):
        repo.conn.execute("UPDATE records SET tag_uid = '04a22b7f1c6880' WHERE number = 1")  # lowercase
    with pytest.raises(sqlite3.IntegrityError):
        repo.conn.execute("UPDATE records SET preferred_backend = 'youtube' WHERE number = 1")


def test_migrations_are_idempotent(tmp_path):
    path = tmp_path / "records.db"
    Repository.open(path).close()
    r = Repository.open(path)
    assert schema_version(r.conn) == 1
    r.close()


def test_settings_round_trip(repo):
    assert repo.get_setting("volume") is None
    repo.set_setting("volume", "44")
    repo.set_setting("volume", "48")
    assert repo.get_setting("volume") == "48"


def test_set_media_validates_paths_and_uris(repo):
    with pytest.raises(ValueError):
        repo.set_media("mj-beat-it", local_file="../../etc/passwd.mp3")
    with pytest.raises(ValueError):
        repo.set_media("mj-beat-it", spotify_uri="spotify:album:123")
    updated = repo.set_media("mj-beat-it", spotify_uri="spotify:track:" + "a" * 22, preferred_backend=Backend.SPOTIFY)
    assert updated.media_ref().ref.startswith("spotify:track:")
