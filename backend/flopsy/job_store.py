"""
SQLite-backed job persistence for the queue.

Stores job metadata (not image data) for history, crash recovery, and
browsing past jobs. Uses WAL mode for concurrent read/write safety.
"""

from __future__ import annotations

__all__ = ["JobStore"]

import json
import logging
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DB_PATH = Path.home() / ".flopsy" / "queue.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    params TEXT NOT NULL DEFAULT '{}',
    result TEXT,
    error TEXT,
    priority INTEGER NOT NULL DEFAULT 10,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    current_step INTEGER NOT NULL DEFAULT 0,
    total_steps INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);
"""


class JobStore:
    """SQLite persistence for job metadata.

    All methods are synchronous and run in the calling thread.
    SQLite in WAL mode handles the low write frequency (a few per second
    during job transitions) without contention.
    """

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> None:
        """Open the database connection and create schema."""
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.execute("PRAGMA journal_mode=WAL")
        # NORMAL + WAL: fsync at checkpoint, not every commit.
        # Survives app crashes (ACID). On power failure, committed
        # transactions since last checkpoint may be lost — acceptable
        # for job history metadata.
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def save_job(self, job) -> None:
        """Insert or update a job record (true upsert)."""
        if not self._conn:
            return

        self._conn.execute(
            """INSERT INTO jobs
            (id, type, status, params, result, error, priority,
             created_at, started_at, completed_at, current_step, total_steps)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                status = excluded.status,
                result = excluded.result,
                error = excluded.error,
                started_at = excluded.started_at,
                completed_at = excluded.completed_at,
                current_step = excluded.current_step,
                total_steps = excluded.total_steps""",
            (
                job.id,
                job.type.value,
                job.status.value,
                json.dumps(job.params),
                json.dumps(job.result) if job.result else None,
                job.error,
                job.priority,
                job.created_at.isoformat(),
                job.started_at.isoformat() if job.started_at else None,
                job.completed_at.isoformat() if job.completed_at else None,
                job.current_step,
                job.total_steps,
            ),
        )
        self._conn.commit()

    def recover_crashed_jobs(self) -> int:
        """Mark any 'running' or 'queued' jobs as 'failed' on startup.

        If the backend crashed, these jobs were interrupted. They need
        to be marked failed so the user knows what happened.
        """
        if not self._conn:
            return 0

        cursor = self._conn.execute(
            "UPDATE jobs SET status = 'failed', "
            "error = 'Backend restarted — job did not complete' "
            "WHERE status IN ('running', 'queued')"
        )
        self._conn.commit()
        count = cursor.rowcount
        if count > 0:
            logger.warning(f"Recovered {count} interrupted job(s) on startup")
        return count

    def get_recent_jobs(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent jobs for the history view."""
        if not self._conn:
            return []

        cursor = self._conn.execute(
            "SELECT id, type, status, params, result, error, priority, "
            "created_at, started_at, completed_at, current_step, total_steps "
            "FROM jobs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        rows = cursor.fetchall()
        return [
            {
                "id": r[0], "type": r[1], "status": r[2],
                "params": json.loads(r[3]) if r[3] else {},
                "result": json.loads(r[4]) if r[4] else None,
                "error": r[5], "priority": r[6],
                "created_at": r[7], "started_at": r[8],
                "completed_at": r[9],
                "current_step": r[10], "total_steps": r[11],
            }
            for r in rows
        ]

    def delete_old_jobs(self, keep_days: int = 30) -> int:
        """Prune jobs older than keep_days."""
        if not self._conn:
            return 0

        cutoff = (datetime.now(timezone.utc) - timedelta(days=keep_days)).isoformat()
        cursor = self._conn.execute(
            "DELETE FROM jobs WHERE completed_at IS NOT NULL "
            "AND completed_at < ?",
            (cutoff,),
        )
        self._conn.commit()
        return cursor.rowcount
