"""Antrian job sederhana di SQLite: status per job, retry dengan backoff, resume setelah restart.

Status:
  queued -> running -> awaiting_approval -> approved -> published
                    \\-> (gagal) queued lagi dengan backoff, atau failed setelah max_attempts
  awaiting_approval -> rejected
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .db import DB, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    topic TEXT,
    current_stage TEXT,
    attempts INTEGER DEFAULT 0,
    next_attempt_at TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
"""

ACTIVE = ("queued", "running")


@dataclass
class QueuedJob:
    id: str
    status: str
    topic: str | None
    current_stage: str | None
    attempts: int
    next_attempt_at: str | None
    error: str | None
    created_at: str
    updated_at: str


class JobQueue:
    def __init__(self, db: DB, max_attempts: int = 3, backoff_minutes: float = 5):
        self.db = db
        self.max_attempts = max_attempts
        self.backoff = backoff_minutes
        with db.conn() as c:
            c.executescript(SCHEMA)

    def _row(self, r) -> QueuedJob | None:
        return QueuedJob(**dict(r)) if r else None

    def enqueue(self, job_id: str, topic: str | None = None) -> QueuedJob:
        now = utcnow().isoformat()
        with self.db.conn() as c:
            c.execute("INSERT INTO jobs(id,status,topic,attempts,created_at,updated_at) VALUES (?,?,?,0,?,?)",
                      (job_id, "queued", topic, now, now))
        return self.get(job_id)

    def get(self, job_id: str) -> QueuedJob | None:
        with self.db.conn() as c:
            return self._row(c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def list(self, status: str | None = None, limit: int = 100) -> list[QueuedJob]:
        with self.db.conn() as c:
            if status:
                rows = c.execute("SELECT * FROM jobs WHERE status=? ORDER BY created_at DESC LIMIT ?",
                                 (status, limit)).fetchall()
            else:
                rows = c.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._row(r) for r in rows]

    def set_status(self, job_id: str, status: str, *, error: str | None = None, stage: str | None = None) -> None:
        with self.db.conn() as c:
            c.execute("UPDATE jobs SET status=?, error=COALESCE(?, error), current_stage=COALESCE(?, current_stage),"
                      " updated_at=? WHERE id=?", (status, error, stage, utcnow().isoformat(), job_id))

    def set_stage(self, job_id: str, stage: str) -> None:
        with self.db.conn() as c:
            c.execute("UPDATE jobs SET current_stage=?, updated_at=? WHERE id=?",
                      (stage, utcnow().isoformat(), job_id))

    def claim_next(self, now: datetime | None = None) -> QueuedJob | None:
        """Ambil satu job yang siap jalan dan tandai running (atomic)."""
        now = now or utcnow()
        with self.db.conn() as c:
            r = c.execute("SELECT * FROM jobs WHERE status='queued' AND (next_attempt_at IS NULL OR next_attempt_at<=?)"
                          " ORDER BY created_at LIMIT 1", (now.isoformat(),)).fetchone()
            if not r:
                return None
            c.execute("UPDATE jobs SET status='running', attempts=attempts+1, updated_at=? WHERE id=? AND status='queued'",
                      (now.isoformat(), r["id"]))
        return self.get(r["id"])

    def fail(self, job_id: str, error: str, *, retryable: bool = True, now: datetime | None = None) -> str:
        """Catat kegagalan. Kembalikan status baru: queued (akan diulang) atau failed."""
        now = now or utcnow()
        job = self.get(job_id)
        if retryable and job and job.attempts < self.max_attempts:
            delay = timedelta(minutes=self.backoff * 2 ** (job.attempts - 1))
            with self.db.conn() as c:
                c.execute("UPDATE jobs SET status='queued', error=?, next_attempt_at=?, updated_at=? WHERE id=?",
                          (error, (now + delay).isoformat(), now.isoformat(), job_id))
            return "queued"
        self.set_status(job_id, "failed", error=error)
        return "failed"

    def recover(self) -> int:
        """Setelah VPS restart: job yang tertinggal 'running' dikembalikan ke antrian (resume dari tahap terakhir)."""
        with self.db.conn() as c:
            cur = c.execute("UPDATE jobs SET status='queued', next_attempt_at=NULL, updated_at=? WHERE status='running'",
                            (utcnow().isoformat(),))
            return cur.rowcount

    def counts(self) -> dict[str, int]:
        with self.db.conn() as c:
            return {r[0]: r[1] for r in c.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status").fetchall()}

    def created_today(self, tz_offset_hours: float = 7) -> int:
        tz = timezone(timedelta(hours=tz_offset_hours))
        start = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        with self.db.conn() as c:
            return c.execute("SELECT COUNT(*) FROM jobs WHERE created_at>=?", (start.isoformat(),)).fetchone()[0]
