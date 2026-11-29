"""Milestone 7: unggah video yang sudah di-approve ke YouTube Shorts dan Instagram Reels, lalu pantau views.

Alur: `decide(approve)` (atau mode auto) mengubah status job menjadi `approved`. Worker `serve` memanggil
`publish_pending` yang mengunggah ke platform yang diaktifkan di config. Hasil per platform disimpan di tabel
`publications` sehingga upload ulang setelah error tidak menggandakan video. Semua platform berhasil -> `published`.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from ..context import Context
from ..db import utcnow
from ..models import PlatformMeta
from .base import Post, PublishError, Publisher, PublishResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS publications (
    job_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    remote_id TEXT NOT NULL,
    url TEXT,
    published_at TEXT NOT NULL,
    views INTEGER,
    views_updated_at TEXT,
    PRIMARY KEY (job_id, platform)
);
"""
MAX_PUBLISH_ATTEMPTS = 3
RETRY_MINUTES = 15

__all__ = ["Post", "PublishError", "PublishResult", "Publisher", "make_publishers", "publish_job",
           "publish_pending", "refresh_stats", "publications"]


def _init(ctx: Context) -> None:
    with ctx.db.conn() as c:
        c.executescript(SCHEMA)


def make_publishers(ctx: Context) -> dict[str, Publisher]:
    p = ctx.settings.publish
    out: dict[str, Publisher] = {}
    if p.youtube:
        from .youtube import YouTubePublisher
        out["youtube"] = YouTubePublisher(p.youtube_privacy, p.youtube_category)
    if p.instagram:
        from .instagram import InstagramPublisher
        out["instagram"] = InstagramPublisher(p.graph_version, p.instagram_api_host, p.instagram_share_to_feed)
    return out


def build_post(ctx: Context, job_id: str) -> Post:
    out = ctx.settings.outbox_dir / job_id
    if not (out / "video.mp4").exists():
        raise PublishError(f"Outbox {out} tidak berisi video.mp4", retryable=False)
    meta = PlatformMeta.model_validate_json((out / "metadata.json").read_text(encoding="utf-8"))
    tags = " ".join(meta.hashtags)
    note = ctx.settings.publish.ai_disclosure.strip()
    join = lambda *parts: "\n\n".join(x for x in parts if x)  # noqa: E731
    return Post(video=out / "video.mp4", cover=(out / "cover.jpg") if (out / "cover.jpg").exists() else None,
                title=meta.youtube_title, description=join(meta.youtube_description, tags, note),
                tags=meta.youtube_tags, caption=join(meta.instagram_caption, tags, note))


def publications(ctx: Context, job_id: str | None = None) -> list[dict[str, Any]]:
    _init(ctx)
    with ctx.db.conn() as c:
        if job_id:
            rows = c.execute("SELECT * FROM publications WHERE job_id=?", (job_id,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM publications ORDER BY published_at DESC LIMIT 200").fetchall()
    return [dict(r) for r in rows]


def _failures(ctx: Context, job_id: str) -> int:
    with ctx.db.conn() as c:
        return c.execute("SELECT COUNT(*) FROM events WHERE job_id=? AND stage='publish' AND type='job_failed'",
                         (job_id,)).fetchone()[0]


def publish_job(ctx: Context, queue, job_id: str, tg=None, publishers: dict[str, Publisher] | None = None) -> str:
    """Unggah satu job ke semua platform yang aktif. Kembalikan status job yang baru."""
    _init(ctx)
    publishers = make_publishers(ctx) if publishers is None else publishers
    if not publishers:
        return queue.get(job_id).status
    sctx = ctx.for_stage(job_id, "publish")
    done = {p["platform"]: p for p in publications(ctx, job_id)}
    todo = [name for name in publishers if name not in done]
    links = [f"{p['platform']}: {p['url']}" for p in done.values()]
    if todo:
        sctx.emit("job_started", platforms=todo)
    try:
        post = build_post(ctx, job_id)
        for i, name in enumerate(todo):
            sctx.progress(100 * i / len(todo), f"Mengunggah ke {name}")
            res = publishers[name].upload(post)
            with ctx.db.conn() as c:
                c.execute("INSERT OR REPLACE INTO publications(job_id,platform,remote_id,url,published_at)"
                          " VALUES (?,?,?,?,?)", (job_id, res.platform, res.remote_id, res.url, utcnow().isoformat()))
            sctx.emit("artifact", kind=f"publish_{name}", preview=res.url)
            links.append(f"{name}: {res.url}")
    except Exception as e:
        retryable = isinstance(e, PublishError) and e.retryable
        sctx.emit("job_failed", error=str(e), retryable=retryable)
        final = not retryable or _failures(ctx, job_id) >= MAX_PUBLISH_ATTEMPTS
        if final:
            queue.set_status(job_id, "publish_failed", error=str(e))
            if tg:
                tg.send(f"❌ Upload video {job_id} gagal:\n{e}\nUlangi dengan: python -m studio publish {job_id}")
            return "publish_failed"
        retry_at = utcnow() + timedelta(minutes=RETRY_MINUTES * 2 ** (_failures(ctx, job_id) - 1))
        with ctx.db.conn() as c:
            c.execute("UPDATE jobs SET error=?, next_attempt_at=?, updated_at=? WHERE id=?",
                      (str(e), retry_at.isoformat(), utcnow().isoformat(), job_id))
        return "approved"
    queue.set_status(job_id, "published", stage="publish")
    with ctx.db.conn() as c:
        c.execute("UPDATE jobs SET next_attempt_at=NULL WHERE id=?", (job_id,))
    if todo:
        sctx.emit("job_done", output=json.dumps(links, ensure_ascii=False))
        if tg:
            tg.send("🚀 Video terunggah:\n" + "\n".join(links))
    return "published"


def publish_pending(ctx: Context, queue, tg=None, publishers: dict[str, Publisher] | None = None) -> list[str]:
    """Dipanggil worker: unggah job berstatus `approved` yang jadwal ulangnya sudah lewat."""
    if not ctx.settings.publish.enabled and not publishers:
        return []
    now = utcnow().isoformat()
    with ctx.db.conn() as c:
        ids = [r[0] for r in c.execute(
            "SELECT id FROM jobs WHERE status='approved' AND (next_attempt_at IS NULL OR next_attempt_at<=?)"
            " ORDER BY updated_at LIMIT 5", (now,)).fetchall()]
    return [publish_job(ctx, queue, i, tg, publishers) for i in ids]


def refresh_stats(ctx: Context, publishers: dict[str, Publisher] | None = None, days: int = 30) -> int:
    """Ambil views video 30 hari terakhir; total per job disimpan ke tabel hooks agar ide hook terbaik dipakai lagi."""
    _init(ctx)
    publishers = make_publishers(ctx) if publishers is None else publishers
    since = (utcnow() - timedelta(days=days)).isoformat()
    updated = 0
    with ctx.db.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM publications WHERE published_at>=?", (since,)).fetchall()]
    for row in rows:
        pub = publishers.get(row["platform"])
        if not pub:
            continue
        try:
            views = pub.views(row["remote_id"])
        except Exception as e:
            ctx.log.warning("stats_failed", job=row["job_id"], platform=row["platform"], error=str(e))
            continue
        if views is None:
            continue
        with ctx.db.conn() as c:
            c.execute("UPDATE publications SET views=?, views_updated_at=? WHERE job_id=? AND platform=?",
                      (views, utcnow().isoformat(), row["job_id"], row["platform"]))
        updated += 1
    with ctx.db.conn() as c:
        c.execute("UPDATE hooks SET views=(SELECT SUM(views) FROM publications p WHERE p.job_id=hooks.job_id)"
                  " WHERE chosen=1 AND job_id IN (SELECT job_id FROM publications WHERE views IS NOT NULL)")
    ctx.log.info("stats_refreshed", updated=updated)
    return updated
