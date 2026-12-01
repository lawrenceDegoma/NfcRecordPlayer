"""Parse and validate the canonical ``records.csv`` catalog.

Parsing is all-or-nothing: every row is checked and *all* problems are reported with
line numbers before anything touches the database.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .models import (
    SLUG_PATTERN,
    SPOTIFY_TRACK_URI,
    Backend,
    InvalidUID,
    Record,
    normalize_uid,
)

COLUMNS: tuple[str, ...] = (
    "number",
    "slug",
    "artist",
    "title",
    "tag_uid",
    "preferred_backend",
    "local_file",
    "spotify_uri",
)
MAX_CSV_BYTES = 1024 * 1024
MAX_ROWS = 500
MAX_TEXT = 200

#: Audio containers mpv may open. Playlists (.m3u, .pls, .cue) are deliberately absent:
#: one record plays exactly one file.
AUDIO_EXTENSIONS = frozenset({".mp3", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav"})


class CatalogError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


@dataclass(frozen=True, slots=True)
class CatalogRow:
    line: int
    number: int
    slug: str
    artist: str
    title: str
    tag_uid: str | None
    preferred_backend: Backend
    local_file: str | None
    spotify_uri: str | None


def validate_local_file(value: str) -> str:
    """Validate a media path *relative to the media root*; return it normalized.

    Rejects absolute paths, ``..`` segments, backslashes, control characters and
    non-audio extensions. Existence is checked separately (``validate-media``).
    """
    if not value or value != value.strip():
        raise ValueError("local_file must not be blank or have surrounding spaces")
    if any(ord(ch) < 32 for ch in value) or "\\" in value:
        raise ValueError("local_file contains control characters or backslashes")
    path = PurePosixPath(value)
    if path.is_absolute():
        raise ValueError("local_file must be relative to the media folder, not absolute")
    if ".." in path.parts:
        raise ValueError("local_file must not contain '..'")
    if path.suffix.lower() not in AUDIO_EXTENSIONS:
        allowed = " ".join(sorted(AUDIO_EXTENSIONS))
        raise ValueError(f"local_file must be an audio file ({allowed})")
    return str(path)


def validate_spotify_uri(value: str) -> str:
    if not SPOTIFY_TRACK_URI.fullmatch(value):
        raise ValueError("spotify_uri must look like spotify:track:<22 characters>")
    return value


def parse_catalog_file(path: str | Path) -> list[CatalogRow]:
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise CatalogError([f"{path}: cannot read ({exc.strerror or exc})"]) from None
    if size > MAX_CSV_BYTES:
        raise CatalogError([f"{path}: file is larger than 1 MiB — is this the right file?"])
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise CatalogError([f"{path}: not UTF-8 text (save the CSV as UTF-8)"]) from None
    return parse_catalog(text)


def parse_catalog(text: str) -> list[CatalogRow]:
    """Parse CSV text. Raises :class:`CatalogError` listing every problem found."""
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    problems: list[str] = []
    try:
        header = next(reader, None)
    except csv.Error as exc:
        raise CatalogError([f"line 1: malformed CSV ({exc})"]) from None
    if header is None:
        raise CatalogError(["the catalog is empty (expected a header row)"])
    header = [h.strip() for h in header]
    if sorted(header) != sorted(COLUMNS) or len(header) != len(COLUMNS):
        missing = [c for c in COLUMNS if c not in header]
        extra = [h for h in header if h not in COLUMNS]
        detail = []
        if missing:
            detail.append(f"missing {', '.join(missing)}")
        if extra:
            detail.append(f"unexpected {', '.join(extra)}")
        if not detail:
            detail.append("duplicate column names")
        raise CatalogError([f"line 1: header must be {','.join(COLUMNS)} ({'; '.join(detail)})"])

    rows: list[CatalogRow] = []
    try:
        for raw in reader:
            line = reader.line_num
            if not any(cell.strip() for cell in raw):
                continue  # tolerate blank lines
            if len(rows) >= MAX_ROWS:
                raise CatalogError([f"more than {MAX_ROWS} records — refusing to import"])
            if len(raw) != len(header):
                problems.append(f"line {line}: expected {len(header)} fields, found {len(raw)}")
                continue
            row = dict(zip(header, (cell.strip() for cell in raw), strict=True))
            parsed = _parse_row(line, row, problems)
            if parsed is not None:
                rows.append(parsed)
    except csv.Error as exc:
        problems.append(f"line {reader.line_num}: malformed CSV ({exc})")

    if not rows and not problems:
        problems.append("the catalog has a header but no records")
    problems.extend(_duplicate_problems(rows))
    if problems:
        raise CatalogError(problems)
    return sorted(rows, key=lambda r: r.number)


def _parse_row(line: int, row: dict[str, str], problems: list[str]) -> CatalogRow | None:
    start = len(problems)

    def bad(field: str, message: str) -> None:
        problems.append(f"line {line}: {field}: {message}")

    number = 0
    try:
        number = int(row["number"], 10)
        if not 1 <= number <= 999:
            bad("number", "must be between 1 and 999")
    except ValueError:
        bad("number", f"{row['number']!r} is not a whole number")

    slug = row["slug"]
    if not SLUG_PATTERN.fullmatch(slug) or len(slug) > 64:
        bad("slug", f"{slug!r} must be lowercase letters/digits separated by single hyphens")

    for name in ("artist", "title"):
        value = row[name]
        if not value:
            bad(name, "must not be empty")
        elif len(value) > MAX_TEXT or any(ord(ch) < 32 for ch in value):
            bad(name, "is too long or contains control characters")

    tag_uid: str | None = None
    if row["tag_uid"]:
        try:
            tag_uid = normalize_uid(row["tag_uid"])
        except InvalidUID as exc:
            bad("tag_uid", str(exc))

    backend = Backend.LOCAL
    try:
        backend = Backend(row["preferred_backend"] or "local")
    except ValueError:
        bad("preferred_backend", "must be 'local' or 'spotify'")

    local_file: str | None = None
    if row["local_file"]:
        try:
            local_file = validate_local_file(row["local_file"])
        except ValueError as exc:
            bad("local_file", str(exc))

    spotify_uri: str | None = None
    if row["spotify_uri"]:
        try:
            spotify_uri = validate_spotify_uri(row["spotify_uri"])
        except ValueError as exc:
            bad("spotify_uri", str(exc))

    if len(problems) > start:
        return None
    return CatalogRow(
        line=line,
        number=number,
        slug=slug,
        artist=row["artist"],
        title=row["title"],
        tag_uid=tag_uid,
        preferred_backend=backend,
        local_file=local_file,
        spotify_uri=spotify_uri,
    )


def _duplicate_problems(rows: Iterable[CatalogRow]) -> list[str]:
    problems: list[str] = []
    for field in ("number", "slug", "tag_uid", "local_file", "spotify_uri"):
        first_line: dict[object, int] = {}
        for row in rows:
            value = getattr(row, field)
            if value is None:
                continue
            key = value.casefold() if isinstance(value, str) and field == "local_file" else value
            if key in first_line:
                problems.append(f"line {row.line}: {field}: duplicate of line {first_line[key]} ({value})")
            else:
                first_line[key] = row.line
    return problems


def export_catalog(records: Iterable[Record]) -> str:
    """Serialize records back to the canonical CSV format (for backups)."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for r in records:
        writer.writerow(
            [
                r.number,
                r.slug,
                r.artist,
                r.title,
                r.tag_uid or "",
                r.preferred_backend.value,
                r.local_file or "",
                r.spotify_uri or "",
            ]
        )
    return out.getvalue()
