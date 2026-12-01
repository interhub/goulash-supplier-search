"""Buyer's statuses and notes per supplier, shared across searches, in SQLite ($DATA_DIR/notes.db)."""
from __future__ import annotations

import sqlite3
import threading
import time

from . import limits

STATUSES = ("new", "contacted", "interested", "rejected")
NOTE_MAX = 2000

_lock = threading.Lock()
_db = limits.DATA_DIR / "notes.db"


def _conn() -> sqlite3.Connection:
    limits.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_db)
    conn.execute("CREATE TABLE IF NOT EXISTS notes (supplier TEXT PRIMARY KEY, status TEXT NOT NULL, "
                 "note TEXT NOT NULL, updated REAL NOT NULL)")
    return conn


def get_many(ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    with _lock, _conn() as conn:
        marks = ",".join("?" * len(ids))
        rows = conn.execute(f"SELECT supplier, status, note, updated FROM notes WHERE supplier IN ({marks})", ids)
        return {r[0]: {"status": r[1], "note": r[2], "updated": r[3]} for r in rows}


def save(supplier: str, status: str, note: str) -> dict:
    if status not in STATUSES:
        raise ValueError("unknown status")
    entry = {"status": status, "note": note.strip()[:NOTE_MAX], "updated": time.time()}
    with _lock, _conn() as conn:
        conn.execute("INSERT INTO notes (supplier, status, note, updated) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT(supplier) DO UPDATE SET status=excluded.status, note=excluded.note, "
                     "updated=excluded.updated", (supplier, entry["status"], entry["note"], entry["updated"]))
    return entry
