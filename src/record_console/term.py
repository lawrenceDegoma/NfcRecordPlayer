"""Tiny terminal styling helpers (no third-party dependency).

Colour is used only when writing to a TTY and ``NO_COLOR`` is unset, so logs, pipes
and journald stay clean.
"""

from __future__ import annotations

import os
import shutil
import sys
import unicodedata
from collections.abc import Iterable, Sequence
from typing import TextIO

_CODES = {
    "bold": "1",
    "dim": "2",
    "italic": "3",
    "red": "31",
    "green": "32",
    "yellow": "33",
    "blue": "34",
    "magenta": "35",
    "cyan": "36",
    "grey": "90",
    "amber": "38;5;214",
    "walnut": "38;5;137",
    "cream": "38;5;223",
}


def supports_color(stream: TextIO | None = None) -> bool:
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    return hasattr(stream, "isatty") and stream.isatty()


class Style:
    def __init__(self, enabled: bool | None = None):
        self.enabled = supports_color() if enabled is None else enabled

    def __call__(self, text: object, *styles: str) -> str:
        text = str(text)
        if not self.enabled or not styles:
            return text
        codes = ";".join(_CODES[s] for s in styles)
        return f"\x1b[{codes}m{text}\x1b[0m"

    # semantic shortcuts
    def ok(self, text: object = "✓") -> str:
        return self(text, "green")

    def warn(self, text: object = "!") -> str:
        return self(text, "amber")

    def bad(self, text: object = "✗") -> str:
        return self(text, "red")

    def muted(self, text: object) -> str:
        return self(text, "grey")

    def accent(self, text: object) -> str:
        return self(text, "cream", "bold")


def display_width(text: str) -> int:
    """Printable width, ignoring ANSI escapes and combining marks."""
    width = 0
    in_escape = False
    for ch in text:
        if in_escape:
            if ch == "m":
                in_escape = False
            continue
        if ch == "\x1b":
            in_escape = True
            continue
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def pad(text: str, width: int, align: str = "<") -> str:
    gap = max(0, width - display_width(text))
    if align == ">":
        return " " * gap + text
    if align == "^":
        return " " * (gap // 2) + text + " " * (gap - gap // 2)
    return text + " " * gap


def _char_width(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def truncate(text: str, width: int) -> str:
    """Shorten to ``width`` columns with an ellipsis; safe for styled (ANSI) text."""
    if display_width(text) <= width:
        return text
    out: list[str] = []
    used = 0
    in_escape = False
    for ch in text:
        if in_escape:
            out.append(ch)
            in_escape = ch != "m"
            continue
        if ch == "\x1b":
            out.append(ch)
            in_escape = True
            continue
        if used + _char_width(ch) > width - 1:
            break
        out.append(ch)
        used += _char_width(ch)
    result = "".join(out) + "…"
    return result + "\x1b[0m" if "\x1b" in result else result


def table(
    headers: Sequence[str],
    rows: Iterable[Sequence[str]],
    *,
    style: Style,
    align: Sequence[str] | None = None,
    max_widths: Sequence[int | None] | None = None,
) -> str:
    """Render a borderless, aligned table with a subtle header rule."""
    rows = [list(r) for r in rows]
    align = list(align or ["<"] * len(headers))
    limits = list(max_widths or [None] * len(headers))
    for r in rows:
        for i, cell in enumerate(r):
            if limits[i]:
                r[i] = truncate(cell, limits[i])  # type: ignore[arg-type]
    widths = [display_width(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], display_width(cell))
    gap = "  "
    head = gap.join(pad(style(h, "grey", "bold"), widths[i], align[i]) for i, h in enumerate(headers))
    rule = style(gap.join("─" * w for w in widths), "grey")
    body = [gap.join(pad(cell, widths[i], align[i]) for i, cell in enumerate(r)).rstrip() for r in rows]
    return "\n".join(["  " + head.rstrip(), "  " + rule, *("  " + line for line in body)])


def banner(title: str, subtitle: str, *, style: Style) -> str:
    """A compact rounded header box."""
    width = max(display_width(title), display_width(subtitle)) + 4
    width = min(max(width, 44), shutil.get_terminal_size((80, 20)).columns - 2)
    inner = width - 4  # two spaces of margin on each side
    top = style("╭" + "─" * width + "╮", "walnut")
    bottom = style("╰" + "─" * width + "╯", "walnut")
    side = style("│", "walnut")
    line1 = side + "  " + pad(style(truncate(title, inner), "cream", "bold"), width - 2) + side
    line2 = side + "  " + pad(style(truncate(subtitle, inner), "grey"), width - 2) + side
    return "\n".join([top, line1, line2, bottom])


def section(title: str, *, style: Style, note: str = "") -> str:
    """An uppercase section heading with an optional (case-preserved) note."""
    heading = style(title.upper(), "walnut", "bold")
    return "\n" + heading + (style(f"  {note}", "grey") if note else "")
