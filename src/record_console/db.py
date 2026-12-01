"""SQLite schema migrations and the record repository.

Writes are rare (enrollment, seeding, throttled volume saves) and power may be cut
by the rear switch, so the database runs in WAL mode with ``synchronous=FULL``.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from .catalog import CatalogRow, validate_local_file, validate_spotify_uri
from .models import Backend, Record, normalize_uid, redact_uid

_MIGRATION_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


class RepositoryError(Exception):
    """Base class for user-facing database errors."""


class UnknownRecord(RepositoryError):
    pass


class DuplicateTag(RepositoryError):
    pass


class SeedConflict(RepositoryError):
    pass


_UNSET = object()


@dataclass
class SeedReport:
    inserted: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    #: "slug: column" entries where a blank database field was filled from the CSV.
    filled: list[str] = field(default_factory=list)
    #: Owner-managed values that differ from the CSV and were deliberately kept.
    kept: list[str] = field(default_factory=list)
    extra_in_db: list[str] = field(default_factory=list)
    dry_run: bool = False

    @property
    def total(self) -> int:
        return len(self.inserted) + len(self.updated) + len(self.unchanged)


# --------------------------------------------------------------------------- migrations


def _migrations() -> list[tuple[int, str, str]]:
    folder = resources.files("record_console").joinpath("migrations")
    found = []
    for entry in folder.iterdir():
        match = _MIGRATION_NAME.match(entry.name)
        if match:
            found.append((int(match.group(1)), match.group(2), entry.read_text(encoding="utf-8")))
    found.sort()
    versions = [v for v, _, _ in found]
    if versions != list(range(1, len(versions) + 1)):
        raise RuntimeError(f"migration files are not numbered 0001..N consecutively: {versions}")
    return found


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations; each runs in its own transaction. Returns the version."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        " version INTEGER PRIMARY KEY,"
        " name TEXT NOT NULL,"
        " applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    )
    current = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_version").fetchone()[0]
    for version, name, sql in _migrations():
        if version <= current:
            continue
        try:
            # executescript() commits implicitly first, so the explicit BEGIN/COMMIT
            # makes each migration atomic together with its schema_version row.
            conn.executescript(
                f"BEGIN IMMEDIATE;\n{sql}\n"
                f"INSERT INTO schema_version(version, name) VALUES ({version}, '{name}');\n"
                "COMMIT;"
            )
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        current = version
    return current


def schema_version(conn: sqlite3.Connection) -> int:
    try:
        return conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_version").fetchone()[0]
    except sqlite3.OperationalError:
        return 0


# --------------------------------------------------------------------------- repository


def _row_to_record(row: sqlite3.Row) -> Record:
    return Record(
        id=row["id"],
        number=row["number"],
        slug=row["slug"],
        artist=row["artist"],
        title=row["title"],
        tag_uid=row["tag_uid"],
        preferred_backend=Backend(row["preferred_backend"]),
        local_file=row["local_file"],
        spotify_uri=row["spotify_uri"],
        enabled=bool(row["enabled"]),
    )


class Repository:
    """All database access goes through here. Not thread-safe: callers serialize access
    (at runtime only the engine thread touches it)."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @classmethod
    def open(cls, path: str | Path, *, create: bool = True) -> Repository:
        """Open (and migrate) the database. ``":memory:"`` is supported for tests."""
        target = str(path)
        if target != ":memory:":
            p = Path(path)
            if not create and not p.exists():
                raise RepositoryError(f"database {p} does not exist — run `record-console init-db`")
            p.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False: the connection is created during startup and then
        # used only by the engine thread. Access is serialized by design, never shared.
        conn = sqlite3.connect(target, isolation_level=None, timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        if target != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = FULL")
        migrate(conn)
        return cls(conn)

    def close(self) -> None:
        try:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            # Fold the WAL back into the main file so a later power cut loses nothing.
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        self.conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    # ----------------------------------------------------------------- queries

    def list_records(self) -> list[Record]:
        rows = self.conn.execute("SELECT * FROM records ORDER BY number").fetchall()
        return [_row_to_record(r) for r in rows]

    def get_by_slug(self, slug: str) -> Record | None:
        row = self.conn.execute("SELECT * FROM records WHERE slug = ?", (slug,)).fetchone()
        return _row_to_record(row) if row else None

    def get_by_number(self, number: int) -> Record | None:
        row = self.conn.execute("SELECT * FROM records WHERE number = ?", (number,)).fetchone()
        return _row_to_record(row) if row else None

    def get_by_uid(self, uid: str) -> Record | None:
        row = self.conn.execute("SELECT * FROM records WHERE tag_uid = ?", (normalize_uid(uid),)).fetchone()
        return _row_to_record(row) if row else None

    def require(self, slug: str) -> Record:
        record = self.get_by_slug(slug)
        if record is None:
            raise UnknownRecord(f"no record with slug {slug!r} (see `record-console list`)")
        return record

    # ----------------------------------------------------------------- mutations

    def assign_tag(self, slug: str, uid: str, *, replace: bool = False) -> Record:
        """Attach a tag UID to a record. Never steals a tag from another record."""
        uid = normalize_uid(uid)
        with self.transaction():
            record = self.require(slug)
            owner = self.get_by_uid(uid)
            if owner is not None and owner.slug != slug:
                raise DuplicateTag(
                    f"tag {redact_uid(uid)} is already assigned to {owner.label}; "
                    f"run `record-console unassign {owner.slug}` first"
                )
            if record.tag_uid and record.tag_uid != uid and not replace:
                raise DuplicateTag(
                    f"{record.label} already has tag {redact_uid(record.tag_uid)}; pass --replace to swap it"
                )
            self.conn.execute("UPDATE records SET tag_uid = ? WHERE id = ?", (uid, record.id))
        return self.require(slug)

    def clear_tag(self, slug: str) -> Record:
        with self.transaction():
            record = self.require(slug)
            self.conn.execute("UPDATE records SET tag_uid = NULL WHERE id = ?", (record.id,))
        return self.require(slug)

    def set_media(
        self,
        slug: str,
        *,
        local_file: str | None | object = _UNSET,
        spotify_uri: str | None | object = _UNSET,
        preferred_backend: Backend | object = _UNSET,
    ) -> Record:
        """Update playback references. Pass ``None`` to clear a field."""
        updates: dict[str, object] = {}
        if local_file is not _UNSET:
            updates["local_file"] = validate_local_file(local_file) if local_file else None  # type: ignore[arg-type]
        if spotify_uri is not _UNSET:
            updates["spotify_uri"] = validate_spotify_uri(spotify_uri) if spotify_uri else None  # type: ignore[arg-type]
        if preferred_backend is not _UNSET:
            updates["preferred_backend"] = Backend(preferred_backend).value  # type: ignore[arg-type]
        if not updates:
            return self.require(slug)
        with self.transaction():
            record = self.require(slug)
            if updates.get("spotify_uri"):
                dup = self.conn.execute(
                    "SELECT slug FROM records WHERE spotify_uri = ? AND id != ?",
                    (updates["spotify_uri"], record.id),
                ).fetchone()
                if dup:
                    raise SeedConflict(f"that Spotify URI is already used by {dup['slug']}")
            assignments = ", ".join(f"{column} = ?" for column in updates)
            self.conn.execute(f"UPDATE records SET {assignments} WHERE id = ?", (*updates.values(), record.id))
        return self.require(slug)

    def set_enabled(self, slug: str, enabled: bool) -> Record:
        with self.transaction():
            record = self.require(slug)
            self.conn.execute("UPDATE records SET enabled = ? WHERE id = ?", (int(enabled), record.id))
        return self.require(slug)

    # ----------------------------------------------------------------- seeding

    def seed(self, rows: Sequence[CatalogRow], *, dry_run: bool = False) -> SeedReport:
        """Idempotently upsert catalog rows by slug.

        * New slugs are inserted with every CSV field.
        * Existing records get number/artist/title from the CSV (the catalog is the
          source of truth for metadata).
        * ``tag_uid``, ``local_file``, ``spotify_uri`` and ``preferred_backend`` are
          owner-managed: a blank database value is filled from the CSV, but a value
          already in the database is **never overwritten** — differences are reported.
        * Records missing from the CSV are reported, never deleted.

        ``dry_run`` executes the exact same statements and rolls them back.
        """
        report = SeedReport(dry_run=dry_run)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            self._seed(rows, report)
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("ROLLBACK" if dry_run else "COMMIT")
        return report

    def _seed(self, rows: Sequence[CatalogRow], report: SeedReport) -> None:
        existing = {r.slug: r for r in self.list_records()}
        csv_slugs = {row.slug for row in rows}

        # Tag ownership must stay unique across the whole table, including records the
        # CSV does not mention.
        for row in rows:
            if row.tag_uid is None:
                continue
            owner = self.get_by_uid(row.tag_uid)
            if owner is not None and owner.slug != row.slug:
                raise SeedConflict(
                    f"line {row.line}: tag {redact_uid(row.tag_uid)} for {row.slug} is already assigned to {owner.slug}"
                )

        # Park renumbered records on unused high numbers so reordering the catalog can't
        # trip UNIQUE(number) half-way through the transaction.
        for row in rows:
            current = existing.get(row.slug)
            if current is not None and current.number != row.number:
                self.conn.execute("UPDATE records SET number = ? WHERE id = ?", (_PARK_BASE + current.id, current.id))

        for row in rows:
            current = existing.get(row.slug)
            try:
                if current is None:
                    self._insert(row)
                    report.inserted.append(row.slug)
                else:
                    self._merge(row, current, report)
            except sqlite3.IntegrityError as exc:
                raise SeedConflict(f"line {row.line}: {row.slug}: {_explain(exc)}") from None

        report.extra_in_db = sorted(set(existing) - csv_slugs)

    def _insert(self, row: CatalogRow) -> None:
        self.conn.execute(
            "INSERT INTO records (number, slug, artist, title, tag_uid, preferred_backend,"
            " local_file, spotify_uri) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                row.number,
                row.slug,
                row.artist,
                row.title,
                row.tag_uid,
                row.preferred_backend.value,
                row.local_file,
                row.spotify_uri,
            ),
        )

    def _merge(self, row: CatalogRow, current: Record, report: SeedReport) -> None:
        updates: dict[str, object] = {}
        for column in ("number", "artist", "title"):
            if getattr(current, column) != getattr(row, column):
                updates[column] = getattr(row, column)
        for column in ("tag_uid", "local_file", "spotify_uri"):
            incoming = getattr(row, column)
            stored = getattr(current, column)
            if incoming is None or incoming == stored:
                continue
            if stored is None:
                updates[column] = incoming
                report.filled.append(f"{row.slug}: {column}")
            else:
                shown = redact_uid(stored) if column == "tag_uid" else stored
                report.kept.append(f"{row.slug}: kept existing {column} ({shown}); the CSV differs")
        if row.preferred_backend != current.preferred_backend:
            report.kept.append(
                f"{row.slug}: kept preferred_backend={current.preferred_backend.value}; "
                f"the CSV says {row.preferred_backend.value}"
            )
        if updates:
            assignments = ", ".join(f"{column} = ?" for column in updates)
            self.conn.execute(f"UPDATE records SET {assignments} WHERE id = ?", (*updates.values(), current.id))
            report.updated.append(row.slug)
        else:
            report.unchanged.append(row.slug)

    # ----------------------------------------------------------------- settings

    def get_setting(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        """Atomic upsert (single statement, its own implicit transaction)."""
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP",
            (key, value),
        )


_PARK_BASE = 1_000_000


def _explain(exc: sqlite3.IntegrityError) -> str:
    message = str(exc)
    if "records.number" in message:
        return "its number is already used by a record that is not in the CSV"
    if "tag_uid" in message:
        return "its tag is already assigned to another record"
    return message
