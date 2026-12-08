from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  group_id TEXT NOT NULL,
  name TEXT NOT NULL,
  state TEXT NOT NULL,
  writes_held INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS freeze_state (
  group_id TEXT PRIMARY KEY,
  frozen INTEGER NOT NULL DEFAULT 0,
  since TEXT,
  reason TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS pending_signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  group_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  sig TEXT NOT NULL,
  status TEXT NOT NULL,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  ledger_code TEXT,
  sink_code TEXT
);
CREATE TABLE IF NOT EXISTS sig_hold_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL UNIQUE,
  seq INTEGER NOT NULL,
  group_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  sig TEXT NOT NULL,
  status TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT '挂起信号口',
  enqueued_at TEXT NOT NULL,
  delivered_at TEXT
);
CREATE TABLE IF NOT EXISTS sig_drop_sink (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL UNIQUE,
  seq INTEGER NOT NULL,
  group_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  sig TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '挂起丢弃',
  dropped_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT '沉没'
);
CREATE TABLE IF NOT EXISTS inflight_writes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  group_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  status TEXT NOT NULL,
  at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS policy (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  signal_fate TEXT NOT NULL,
  write_fate TEXT NOT NULL,
  half_freeze_rollback INTEGER NOT NULL,
  cross_group_block INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  kind TEXT NOT NULL,
  detail TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _migrate(con: sqlite3.Connection) -> None:
    """Idempotently add columns that older databases may not have."""
    cols = {r["name"] for r in con.execute("PRAGMA table_info(pending_signals)")}
    for name in ("ledger_code", "sink_code"):
        if name not in cols:
            con.execute(f"ALTER TABLE pending_signals ADD COLUMN {name} TEXT")


def init_db(db_path: Path | None = None) -> None:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=30000")
        con.executescript(SCHEMA)
        _migrate(con)
    finally:
        con.close()


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(DB_PATH), timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA foreign_keys=ON")
    return con


@contextmanager
def db():
    con = connect()
    try:
        yield con
        if con.in_transaction:
            con.commit()
    except Exception:
        if con.in_transaction:
            con.rollback()
        raise
    finally:
        con.close()


def begin(con: sqlite3.Connection) -> None:
    """Open a write transaction. Serialises thaw against late injections."""
    con.execute("BEGIN IMMEDIATE")


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def one(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def log(con, kind: str, detail: str) -> None:
    con.execute("INSERT INTO events(kind, detail) VALUES (?, ?)", (kind, detail))
