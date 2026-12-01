"""Terminal presentation helpers: widths, truncation and boxes stay tidy."""

from __future__ import annotations

from record_console.term import Style, banner, display_width, table, truncate

COLOR = Style(True)
PLAIN = Style(False)


def test_display_width_ignores_ansi_and_counts_accents_once():
    assert display_width(COLOR("Jhené", "amber", "bold")) == 5


def test_truncate_keeps_styles_balanced_and_fits():
    styled = "Michael " + COLOR("—", "grey") + " The Way You Make Me Feel"
    short = truncate(styled, 15)
    assert display_width(short) == 15
    assert short.endswith("…\x1b[0m")
    assert truncate("short", 15) == "short"


def test_banner_never_exceeds_the_terminal(monkeypatch):
    monkeypatch.setenv("COLUMNS", "60")
    box = banner("Record Console diagnostics", "config " + "/very/long/path" * 10, style=PLAIN)
    widths = {display_width(line) for line in box.splitlines()}
    assert widths == {60}


def test_table_has_no_trailing_whitespace():
    out = table(["#", "Song"], [["01", "Beat It"], ["02", "Golden"]], style=PLAIN)
    assert all(line == line.rstrip() for line in out.splitlines())
