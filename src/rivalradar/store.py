"""SQLite storage: runs, per-rival snapshots (JSON + content hash), HTTP cache."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    rival TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE(run_id, rival)
);
CREATE TABLE IF NOT EXISTS http_cache (
    url TEXT PRIMARY KEY,
    etag TEXT,
    last_modified TEXT,
    body TEXT NOT NULL
);
"""


def content_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, path: str | Path = ".rivalradar.db"):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- runs / snapshots ------------------------------------------------
    def add_run(self, payloads: dict[str, dict], created_at: str | None = None) -> int:
        created_at = created_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.conn:
            cur = self.conn.execute("INSERT INTO runs (created_at) VALUES (?)", (created_at,))
            run_id = cur.lastrowid
            for rival, payload in payloads.items():
                self.conn.execute(
                    "INSERT INTO snapshots (run_id, rival, content_hash, payload) VALUES (?, ?, ?, ?)",
                    (run_id, rival, content_hash(payload),
                     json.dumps(payload, ensure_ascii=False)),
                )
        return run_id

    def runs(self) -> list[dict]:
        rows = self.conn.execute(
            """SELECT r.id, r.created_at, COUNT(s.id) AS rivals
               FROM runs r LEFT JOIN snapshots s ON s.run_id = r.id
               GROUP BY r.id ORDER BY r.id"""
        ).fetchall()
        return [dict(r) for r in rows]

    def get_run(self, run_id: int) -> dict[str, dict]:
        rows = self.conn.execute(
            "SELECT rival, payload FROM snapshots WHERE run_id = ?", (run_id,)
        ).fetchall()
        if not rows:
            raise KeyError(f"no snapshot run with id {run_id}")
        return {r["rival"]: json.loads(r["payload"]) for r in rows}

    def run_time(self, run_id: int) -> str:
        row = self.conn.execute("SELECT created_at FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(f"no snapshot run with id {run_id}")
        return row["created_at"]

    def latest_two(self) -> tuple[int, int]:
        ids = [r["id"] for r in self.runs()]
        if len(ids) < 2:
            raise ValueError(
                f"need at least two snapshot runs to diff (found {len(ids)}); "
                "run `rivalradar snapshot` again later"
            )
        return ids[-2], ids[-1]

    # -- HTTP conditional-request cache ----------------------------------
    def get(self, url: str) -> dict | None:
        row = self.conn.execute(
            "SELECT etag, last_modified, body FROM http_cache WHERE url = ?", (url,)
        ).fetchone()
        return dict(row) if row else None

    def put(self, url: str, etag: str | None, last_modified: str | None, body: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO http_cache (url, etag, last_modified, body) VALUES (?, ?, ?, ?)",
                (url, etag, last_modified, body),
            )
