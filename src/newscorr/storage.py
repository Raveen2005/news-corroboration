"""STEP 3: SQLite storage.

Tests that check this file:  pytest tests/test_storage.py

Why SQLite: it is a single file, needs no server, and ships with Python.
That is plenty for ~10 outlets. The SQL is standard enough that moving to
Postgres later (for a hosted API) is mostly a connection change.

Read SCHEMA first. It is the "shape" of all the data this project keeps.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id            INTEGER PRIMARY KEY,
    outlet_id     TEXT NOT NULL,
    url           TEXT NOT NULL UNIQUE,      -- normalised URL; the dedup key
    title         TEXT NOT NULL,
    feed_summary  TEXT,                      -- the teaser the RSS feed gave us
    body          TEXT,                      -- extracted text; private, never republished
    published_at  TEXT,                      -- ISO 8601 UTC, from the feed
    fetched_at    TEXT NOT NULL,             -- when we collected it
    wire_hint     TEXT,                      -- e.g. 'AFP' if the text credits a wire
    content_hash  TEXT,                      -- sha256 of body, spots identical copies fast
    status        TEXT NOT NULL              -- 'ok', 'no_text', 'blocked', 'error'
);
CREATE INDEX IF NOT EXISTS idx_articles_outlet ON articles(outlet_id);
CREATE INDEX IF NOT EXISTS idx_articles_published ON articles(published_at);
CREATE INDEX IF NOT EXISTS idx_articles_hash ON articles(content_hash);

-- Remembers ETag / Last-Modified per feed so we can ask "anything new?"
-- and get a cheap 304 Not Modified when nothing changed.
CREATE TABLE IF NOT EXISTS feed_state (
    feed_url       TEXT PRIMARY KEY,
    etag           TEXT,
    last_modified  TEXT,
    last_checked   TEXT,
    last_status    INTEGER
);

CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    new_articles  INTEGER DEFAULT 0,
    errors        INTEGER DEFAULT 0
);

-- STEP 8: events. An "event" is one real-world story (say, "floods in Colombo")
-- that several outlets reported. cluster.py fills these two tables.
CREATE TABLE IF NOT EXISTS events (
    id               INTEGER PRIMARY KEY,
    created_at       TEXT NOT NULL,          -- when the clustering run made it
    headline         TEXT NOT NULL,          -- a representative title, for humans
    first_published  TEXT,                   -- earliest published_at in the group
    n_articles       INTEGER NOT NULL,
    n_outlets        INTEGER NOT NULL,       -- distinct outlets; 2+ means corroborated
    independent_sources INTEGER              -- STEP 9: outlets left after merging copies
);

-- Which articles belong to which event (a "many-to-many link table").
CREATE TABLE IF NOT EXISTS article_events (
    event_id    INTEGER NOT NULL REFERENCES events(id),
    article_id  INTEGER NOT NULL REFERENCES articles(id),
    source_group INTEGER,                    -- STEP 9: same number = copies of one source
    PRIMARY KEY (event_id, article_id)
);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256(text: str | None) -> str | None:
    """Fingerprint of an article body, so identical copies are easy to find.

    TODO:
      - Return None for None or "".
      - Collapse whitespace first (" ".join(text.split())) so "a  b" and "a b" match.
      - Return hashlib.sha256(cleaned.encode("utf-8")).hexdigest().
    """
    if not text:
        return None                              # nothing to fingerprint
    cleaned = " ".join(text.split())             # "a   b" becomes "a b"
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


class Storage:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row  # lets you read rows like row["title"]
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Given to you: add columns that newer steps need to an older database file.

        CREATE TABLE IF NOT EXISTS never changes a table that already exists, so a
        news.db made before step 9 needs ALTER TABLE to get the new columns.
        """
        # f-strings are OK here only because these names are fixed in the code,
        # never user input. (? placeholders can't be used for table/column names.)
        for table, column, kind in [("events", "independent_sources", "INTEGER"),
                                    ("article_events", "source_group", "INTEGER")]:
            existing = {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            if column not in existing:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---- articles -----------------------------------------------------------
    def has_url(self, url: str) -> bool:
        """True if an article with this URL is already stored.

        TODO: run  SELECT 1 FROM articles WHERE url = ?  with (url,) as the
        parameters, and check whether .fetchone() returned something.
        Always use ? placeholders, never f-strings, to build SQL (SQL injection).
        """
        row = self.conn.execute(
            "SELECT 1 FROM articles WHERE url = ?", (url,)
        ).fetchone()
        return row is not None                   # found a row means we already have it

    def add_article(
        self,
        *,
        outlet_id: str,
        url: str,
        title: str,
        feed_summary: str | None,
        body: str | None,
        published_at: str | None,
        wire_hint: str | None,
        status: str,
    ) -> bool:
        """Insert an article. Return True if inserted, False if the URL already existed.

        TODO:
          - Use INSERT OR IGNORE INTO articles (...) VALUES (?, ?, ...). Because url is
            UNIQUE, SQLite silently skips a duplicate instead of raising an error.
          - fetched_at is utcnow(); content_hash is sha256(body).
          - Call self.conn.commit() so the row is really saved.
          - The cursor returned by execute() has .rowcount: 1 if a row was added, 0 if not.
        """
        cur = self.conn.execute(
            """INSERT OR IGNORE INTO articles
               (outlet_id, url, title, feed_summary, body, published_at,
                fetched_at, wire_hint, content_hash, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (outlet_id, url, title, feed_summary, body, published_at,
             utcnow(), wire_hint, sha256(body), status),
        )
        self.conn.commit()                       # actually save it to disk
        return cur.rowcount == 1                 # 1 = added, 0 = duplicate skipped

    def count_by_outlet(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            """SELECT outlet_id, COUNT(*) AS n,
                      SUM(status = 'ok') AS with_text, MAX(published_at) AS latest
               FROM articles GROUP BY outlet_id ORDER BY n DESC"""
        ).fetchall()

    # ---- feed state ---------------------------------------------------------
    def get_feed_state(self, feed_url: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM feed_state WHERE feed_url = ?", (feed_url,)).fetchone()

    def save_feed_state(self, feed_url: str, etag: str | None, last_modified: str | None, status: int) -> None:
        """Given to you: an "upsert" (insert, or update if the row exists).

        COALESCE(new, old) keeps the old ETag when the server sends none,
        which is what happens on a 304 Not Modified reply.
        """
        self.conn.execute(
            """INSERT INTO feed_state (feed_url, etag, last_modified, last_checked, last_status)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(feed_url) DO UPDATE SET
                 etag = COALESCE(excluded.etag, feed_state.etag),
                 last_modified = COALESCE(excluded.last_modified, feed_state.last_modified),
                 last_checked = excluded.last_checked,
                 last_status = excluded.last_status""",
            (feed_url, etag, last_modified, utcnow(), status),
        )
        self.conn.commit()

    # ---- runs ---------------------------------------------------------------
    def start_run(self) -> int:
        cur = self.conn.execute("INSERT INTO runs (started_at) VALUES (?)", (utcnow(),))
        self.conn.commit()
        return cur.lastrowid

    def finish_run(self, run_id: int, new_articles: int, errors: int) -> None:
        self.conn.execute(
            "UPDATE runs SET finished_at = ?, new_articles = ?, errors = ? WHERE id = ?",
            (utcnow(), new_articles, errors, run_id),
        )
        self.conn.commit()
