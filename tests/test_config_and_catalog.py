"""Malformed configuration and catalog input is rejected safely, with clear messages."""

from __future__ import annotations

import pytest

from record_console.catalog import COLUMNS, CatalogError, parse_catalog, parse_catalog_file, validate_local_file
from record_console.config import Config, ConfigError, is_loopback_ws_url, load_config, parse_config
from support import CATALOG, ROOT

HEADER = ",".join(COLUMNS)


# ------------------------------------------------------------------ config


def test_defaults_are_valid_and_match_the_spec():
    config = parse_config("")
    assert config == Config()
    assert config.nfc.stable_reads == 3 and config.nfc.removal_grace_ms == 650
    assert config.controls.max_volume == 85 and config.controls.long_press_shutdown_ms == 3_000
    assert config.hardware.pins.nfc_cs == 5 and config.hardware.pins.led == 25
    assert config.spotify.enabled is False and config.tonearm.enabled is False


def test_example_config_file_is_valid():
    config = load_config(ROOT / "config.example.yaml")
    assert config.behavior.removal_action.value == "stop"


@pytest.mark.parametrize(
    "text, fragment",
    [
        ("nfc: [1, 2]", "nfc: expected a mapping"),
        ("- just a list", "must be a mapping"),
        ("nfc:\n  stable_readz: 3", "unknown key(s) stable_readz"),
        ("nfc:\n  stable_reads: three", "expected a whole number"),
        ("nfc:\n  stable_reads: true", "expected a whole number"),
        ("nfc:\n  stable_reads: 0", "outside the allowed range"),
        ("nfc:\n  removal_grace_ms: 150", "at least two poll intervals"),
        ("behavior:\n  removal_action: explode", "is not one of"),
        ("controls:\n  max_volume: 120", "outside the allowed range"),
        ("controls:\n  default_volume: 95", "outside the allowed range"),
        ("hardware:\n  pins:\n    led: 18", "reserved for I²S BCLK"),
        ("hardware:\n  pins:\n    led: 27", "already used"),
        ("spotify:\n  ws_url: ws://0.0.0.0:8765", "loopback"),
        ("spotify:\n  ws_url: ws://192.168.1.20:8765", "loopback"),
        ("playback:\n  local:\n    extra_args: ['--script=/tmp/x.lua']", "managed by record-console"),
        ("playback:\n  local:\n    extra_args: ['-v']", "must start with '--'"),
        ("logging:\n  level: LOUD", "logging.level"),
        ("nfc: {poll_interval_ms: 100", "not valid YAML"),
        ("shutdown:\n  command: []", "must not be empty"),
    ],
)
def test_malformed_config_is_rejected(text, fragment):
    with pytest.raises(ConfigError) as info:
        parse_config(text)
    assert fragment in str(info.value)


def test_relative_paths_resolve_next_to_the_config(tmp_path):
    cfg = tmp_path / "dev.yaml"
    cfg.write_text("paths:\n  database: data/records.db\n  media_root: music\n", encoding="utf-8")
    config = load_config(cfg)
    assert config.paths.database == (tmp_path / "data/records.db").resolve()
    assert config.source == cfg


def test_missing_config_file_is_a_config_error(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


@pytest.mark.parametrize(
    "url, ok",
    [
        ("ws://127.0.0.1:8765", True),
        ("ws://localhost:9090", True),
        ("ws://[::1]:8765", True),
        ("wss://127.0.0.1:8765", False),
        ("ws://127.0.0.1.evil.example:8765", False),
        ("ws://10.0.0.5:8765", False),
        ("http://127.0.0.1:8765", False),
        ("ws://127.0.0.1:notaport", False),
    ],
)
def test_loopback_url_check(url, ok):
    assert is_loopback_ws_url(url) is ok


# ------------------------------------------------------------------ catalog


def test_canonical_catalog_parses_to_14_rows():
    rows = parse_catalog_file(CATALOG)
    assert len(rows) == 14
    assert len({r.slug for r in rows}) == 14


def test_catalog_accepts_a_utf8_bom_and_crlf(tmp_path):
    path = tmp_path / "records.csv"
    path.write_bytes(b"\xef\xbb\xbf" + CATALOG.read_bytes().replace(b"\n", b"\r\n"))
    assert len(parse_catalog_file(path)) == 14


@pytest.mark.parametrize(
    "body, fragment",
    [
        ("", "has a header but no records"),
        (
            "1,mj-beat-it,Michael Jackson,Beat It,,local,,\n1,styles-golden,Harry Styles,Golden,,local,,",
            "number: duplicate",
        ),
        ("1,mj-beat-it,MJ,Beat It,,local,,\n2,mj-beat-it,MJ,Beat It,,local,,", "slug: duplicate"),
        ("1,a,X,Y,04A22B7F1C6880,local,,\n2,b,X,Z,04:a2:2b:7f:1c:68:80,local,,", "tag_uid: duplicate"),
        ("1,Beat It,MJ,Beat It,,local,,", "slug"),
        ("one,beat-it,MJ,Beat It,,local,,", "not a whole number"),
        ("1,beat-it,,Beat It,,local,,", "artist: must not be empty"),
        ("1,beat-it,MJ,Beat It,XYZ,local,,", "hexadecimal"),
        ("1,beat-it,MJ,Beat It,,vinyl,,", "preferred_backend"),
        ("1,beat-it,MJ,Beat It,,local,../secret.mp3,", "must not contain '..'"),
        ("1,beat-it,MJ,Beat It,,local,/etc/passwd,", "relative"),
        ("1,beat-it,MJ,Beat It,,local,songs/list.m3u,", "audio file"),
        ("1,beat-it,MJ,Beat It,,local,,spotify:album:abc", "spotify_uri"),
        ("1,beat-it,MJ,Beat It,,local", "expected 8 fields"),
        ('1,beat-it,MJ,"Beat It,,local,,', "malformed CSV"),
    ],
)
def test_malformed_catalog_is_rejected(body, fragment):
    with pytest.raises(CatalogError) as info:
        parse_catalog(f"{HEADER}\n{body}\n")
    assert fragment in str(info.value)


def test_catalog_reports_every_problem_at_once():
    body = "x,bad slug,,,ZZ,vinyl,../a.mp3,nope"
    with pytest.raises(CatalogError) as info:
        parse_catalog(f"{HEADER}\n{body}\n")
    assert len(info.value.problems) >= 6


def test_wrong_header_is_rejected():
    with pytest.raises(CatalogError, match="header"):
        parse_catalog("number,slug,artist,title\n1,a,b,c\n")


def test_empty_file_is_rejected():
    with pytest.raises(CatalogError, match="empty"):
        parse_catalog("")


@pytest.mark.parametrize("good", ["beat-it.flac", "Michael Jackson/Beat It.mp3", "a/b/c.OPUS"])
def test_valid_local_files(good):
    assert validate_local_file(good)


@pytest.mark.parametrize("bad", ["", " a.mp3", "a\\b.mp3", "a/../b.mp3", "song.txt", "x\x00.mp3"])
def test_invalid_local_files(bad):
    with pytest.raises(ValueError):
        validate_local_file(bad)
