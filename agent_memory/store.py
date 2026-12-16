"""SQLite storage: every version of every value, plus a log of each recall."""
from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS versions (
  id TEXT PRIMARY KEY,
  seq INTEGER NOT NULL,
  caller TEXT NOT NULL,
  user TEXT NOT NULL,
  subject TEXT NOT NULL,
  key TEXT NOT NULL,
  scope TEXT NOT NULL CHECK (scope IN ('task','profile')),
  task_id TEXT,
  version INTEGER NOT NULL,
  value TEXT,
  source TEXT NOT NULL,
  deleted INTEGER NOT NULL DEFAULT 0,
  evidence TEXT,
  writer TEXT
);
CREATE INDEX IF NOT EXISTS versions_slot ON versions(caller, user, subject, key);
CREATE INDEX IF NOT EXISTS versions_user ON versions(user, subject, key);
CREATE TABLE IF NOT EXISTS requests (
  id TEXT PRIMARY KEY,
  seq INTEGER NOT NULL,
  caller TEXT NOT NULL,
  user TEXT NOT NULL,
  subject TEXT NOT NULL,
  keys TEXT NOT NULL,
  task_id TEXT,
  returned TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS requests_user ON requests(user, subject);
CREATE TABLE IF NOT EXISTS idempotency (
  caller TEXT NOT NULL,
  key TEXT NOT NULL,
  body TEXT NOT NULL,
  result TEXT NOT NULL,
  PRIMARY KEY (caller, key)
);
CREATE TABLE IF NOT EXISTS calls (
  seq INTEGER NOT NULL,
  caller TEXT NOT NULL,
  kind TEXT NOT NULL,
  ms REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS grants (
  user TEXT NOT NULL,
  agent TEXT NOT NULL,      -- an agent address, or * for every agent
  key TEXT NOT NULL,        -- a field name, or * for every field
  can_write INTEGER NOT NULL,
  PRIMARY KEY (user, agent, key)
);
CREATE TABLE IF NOT EXISTS pending (id TEXT PRIMARY KEY, caller TEXT, user TEXT, task_id TEXT, body TEXT);
CREATE INDEX IF NOT EXISTS calls_caller ON calls(caller);
CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""


class Store:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA secure_delete=ON")  # erased values are overwritten on disk
        self.db.execute("PRAGMA journal_mode=WAL") if path != ":memory:" else None
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(versions)")}
        if "writer" not in cols:  # files made before values could be shared
            self.db.execute("ALTER TABLE versions ADD COLUMN writer TEXT")
        self.lock = threading.RLock()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Everything written inside is saved together, or not at all. Hold it for writes only: it cannot be nested."""
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self.db.execute("COMMIT")
            except BaseException:
                if self.db.in_transaction:
                    self.db.execute("ROLLBACK")
                raise

    def next(self, name: str) -> int:
        cur = self.db.execute(
            "INSERT INTO counters(name, value) VALUES (?, 1) "
            "ON CONFLICT(name) DO UPDATE SET value = value + 1 RETURNING value",
            (name,),
        )
        return cur.fetchone()[0]

    def rows(self, caller: str, user: str, subject: str, key: str) -> list[dict]:
        cur = self.db.execute(
            "SELECT * FROM versions WHERE caller=? AND user=? AND subject=? AND key=? ORDER BY seq",
            (caller, user, subject, key),
        )
        return [to_dict(r) for r in cur.fetchall()]

    def keys(self, caller: str, user: str, subject: str | None = None) -> list[tuple[str, str]]:
        sql = "SELECT DISTINCT subject, key FROM versions WHERE caller=? AND user=?"
        args = [caller, user]
        if subject is not None:
            sql += " AND subject=?"
            args.append(subject)
        return [(r[0], r[1]) for r in self.db.execute(sql + " ORDER BY subject, key", args)]


def to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["deleted"] = bool(d["deleted"])
    d["value"] = json.loads(d["value"]) if d.get("value") else None
    return d
