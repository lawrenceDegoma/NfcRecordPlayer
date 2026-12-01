-- 0001: canonical record catalog and small key/value settings store.

CREATE TABLE records (
  id INTEGER PRIMARY KEY,
  number INTEGER NOT NULL UNIQUE CHECK (number >= 1),
  slug TEXT UNIQUE NOT NULL
    CHECK (length(slug) BETWEEN 1 AND 64 AND slug NOT GLOB '*[^a-z0-9-]*'),
  artist TEXT NOT NULL CHECK (length(trim(artist)) > 0),
  title TEXT NOT NULL CHECK (length(trim(title)) > 0),
  tag_uid TEXT UNIQUE
    CHECK (tag_uid IS NULL OR (length(tag_uid) IN (8, 14, 20) AND tag_uid NOT GLOB '*[^0-9A-F]*')),
  preferred_backend TEXT NOT NULL DEFAULT 'local'
    CHECK (preferred_backend IN ('local','spotify')),
  local_file TEXT CHECK (local_file IS NULL OR length(local_file) > 0),
  spotify_uri TEXT CHECK (spotify_uri IS NULL OR spotify_uri GLOB 'spotify:track:*'),
  enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_records_tag_uid
  ON records(tag_uid) WHERE tag_uid IS NOT NULL;

CREATE TRIGGER records_touch_updated_at
AFTER UPDATE ON records
FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN
  UPDATE records SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

CREATE TABLE settings (
  key TEXT PRIMARY KEY CHECK (length(key) > 0),
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
