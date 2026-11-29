"""SQLite kecil untuk event, biaya, dan riwayat topik.

Milestone 5 akan menambah tabel antrian job; skema dibuat idempoten (CREATE IF NOT EXISTS).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    type TEXT NOT NULL,
    job_id TEXT,
    stage TEXT,
    data TEXT
);
CREATE TABLE IF NOT EXISTS costs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    day TEXT NOT NULL,
    job_id TEXT,
    stage TEXT,
    provider TEXT,
    model TEXT,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    units REAL DEFAULT 0,
    usd REAL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS costs_day ON costs(day);
CREATE TABLE IF NOT EXISTS hooks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    job_id TEXT,
    topic TEXT,
    variant TEXT NOT NULL,
    chosen INTEGER DEFAULT 0,
    review_score REAL,
    views INTEGER,
    retention REAL
);
CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    job_id TEXT,
    topic TEXT NOT NULL,
    category TEXT
);
"""

_lock = threading.Lock()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self):
        with _lock:
            c = sqlite3.connect(self.path, timeout=30)
            c.row_factory = sqlite3.Row
            try:
                yield c
                c.commit()
            finally:
                c.close()

    # --- events -------------------------------------------------------
    def add_event(self, type_: str, job_id: str | None, stage: str | None, data: dict) -> None:
        with self.conn() as c:
            c.execute("INSERT INTO events(ts,type,job_id,stage,data) VALUES (?,?,?,?,?)",
                      (utcnow().isoformat(), type_, job_id, stage, json.dumps(data, ensure_ascii=False)))

    def events(self, after_id: int = 0, limit: int = 200) -> list[dict]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM events WHERE id>? ORDER BY id LIMIT ?", (after_id, limit)).fetchall()
        return [dict(r) | {"data": json.loads(r["data"] or "{}")} for r in rows]

    # --- costs --------------------------------------------------------
    def add_cost(self, *, job_id, stage, provider, model, input_tokens=0, output_tokens=0,
                 units=0.0, usd=0.0) -> None:
        now = utcnow()
        with self.conn() as c:
            c.execute(
                "INSERT INTO costs(ts,day,job_id,stage,provider,model,input_tokens,output_tokens,units,usd)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (now.isoformat(), now.date().isoformat(), job_id, stage, provider, model,
                 input_tokens, output_tokens, units, usd))

    def spent_today(self) -> float:
        with self.conn() as c:
            row = c.execute("SELECT COALESCE(SUM(usd),0) FROM costs WHERE day=?",
                            (utcnow().date().isoformat(),)).fetchone()
        return float(row[0])

    def spent_this_month(self, provider: str) -> float:
        first = utcnow().date().replace(day=1).isoformat()
        with self.conn() as c:
            row = c.execute("SELECT COALESCE(SUM(usd),0) FROM costs WHERE day>=? AND provider=?",
                            (first, provider)).fetchone()
        return float(row[0])

    def job_cost(self, job_id: str) -> float:
        with self.conn() as c:
            row = c.execute("SELECT COALESCE(SUM(usd),0) FROM costs WHERE job_id=?", (job_id,)).fetchone()
        return float(row[0])

    def cost_summary(self, days: int = 1) -> list[dict]:
        """Ringkasan biaya per hari, provider, dan model untuk `days` hari terakhir (UTC)."""
        from datetime import timedelta
        since = (utcnow().date() - timedelta(days=days - 1)).isoformat()
        with self.conn() as c:
            rows = c.execute(
                "SELECT day, provider, model, COUNT(*) calls, SUM(input_tokens) input_tokens,"
                " SUM(output_tokens) output_tokens, SUM(usd) usd, COUNT(DISTINCT job_id) jobs"
                " FROM costs WHERE day>=? GROUP BY day, provider, model ORDER BY day DESC, usd DESC",
                (since,)).fetchall()
        return [dict(r) for r in rows]

    # --- hooks: variasi hook disimpan untuk dipelajari (performa diisi saat upload, M7) ---
    def add_hooks(self, job_id: str, topic: str, variants: list[str], chosen: int, score: float) -> None:
        with self.conn() as c:
            c.execute("DELETE FROM hooks WHERE job_id=?", (job_id,))
            for i, v in enumerate(variants):
                c.execute("INSERT INTO hooks(ts,job_id,topic,variant,chosen,review_score) VALUES (?,?,?,?,?,?)",
                          (utcnow().isoformat(), job_id, topic, v, int(i == chosen), score if i == chosen else None))

    def best_hooks(self, limit: int = 5) -> list[str]:
        """Hook terpilih dengan performa terbaik (views jika ada, lalu skor review)."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT variant FROM hooks WHERE chosen=1 ORDER BY COALESCE(views,-1) DESC,"
                " COALESCE(review_score,0) DESC, id DESC LIMIT ?", (limit,)).fetchall()
        return [r[0] for r in rows]

    # --- topics -------------------------------------------------------
    def add_topic(self, job_id: str, topic: str, category: str) -> None:
        with self.conn() as c:
            c.execute("INSERT INTO topics(ts,job_id,topic,category) VALUES (?,?,?,?)",
                      (utcnow().isoformat(), job_id, topic, category))

    def recent_topics(self, limit: int = 100) -> list[str]:
        with self.conn() as c:
            rows = c.execute("SELECT topic FROM topics ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [r[0] for r in rows]

    def category_counts(self, last: int = 20) -> dict[str, int]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT category, COUNT(*) FROM (SELECT category FROM topics ORDER BY id DESC LIMIT ?)"
                " GROUP BY category", (last,)).fetchall()
        return {r[0]: r[1] for r in rows}
