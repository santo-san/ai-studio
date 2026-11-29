"""Operasional: worker antrian, outbox + approval, scheduler, ringkasan biaya, pembersihan aset."""

from __future__ import annotations

import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path

from .context import BudgetExceeded, Context
from .costs import daily_report
from .errors import NonRetryable
from .jobs import Job
from .models import QCReport, Script, VisualPlan
from .notify import Telegram
from .pipeline import run_job
from .queue import JobQueue


def make_queue(ctx: Context) -> JobQueue:
    q = ctx.settings.queue
    return JobQueue(ctx.db, q.max_attempts, q.backoff_minutes)


# ---------------------------------------------------------------- outbox
def caption_text(script: Script, credits: list[str]) -> str:
    m = script.meta
    lines = [
        "=== YOUTUBE ===", f"Judul: {m.youtube_title}", "", m.youtube_description, "",
        " ".join(m.hashtags), f"Tag: {', '.join(m.youtube_tags)}", "",
        "=== INSTAGRAM ===", m.instagram_caption, "", " ".join(m.hashtags), "",
        "Catatan: konten dibuat dengan bantuan AI (narasi suara sintetis"
        + (", gambar AI" if any("AI" in c for c in credits) else "") + "). Aktifkan label konten AI saat upload.",
    ]
    if credits:
        lines += ["", "Kredit visual: " + "; ".join(credits)]
    return "\n".join(lines)


def export_outbox(ctx: Context, job: Job) -> Path:
    out = ctx.settings.outbox_dir / job.id
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(job.root / "render/final.mp4", out / "video.mp4")
    if (job.root / "render/cover.jpg").exists():
        shutil.copy2(job.root / "render/cover.jpg", out / "cover.jpg")
    script = job.read_model("script.json", Script)
    credits: list[str] = []
    if job.exists("visuals/plan.json"):
        for sh in job.read_model("visuals/plan.json", VisualPlan).shots:
            c = sh.credit
            label = f"{c.author} ({c.source})" if c.author else c.source
            if label and label not in credits and c.source != "placeholder":
                credits.append(label)
    (out / "caption.txt").write_text(caption_text(script, credits), encoding="utf-8")
    (out / "metadata.json").write_text(script.meta.model_dump_json(indent=2), encoding="utf-8")
    return out


# ---------------------------------------------------------------- worker
def process_one(ctx: Context, queue: JobQueue, tg: Telegram) -> str | None:
    """Jalankan satu job dari antrian. Kembalikan id job yang diproses (atau None jika kosong)."""
    qj = queue.claim_next()
    if not qj:
        return None
    s = ctx.settings
    jobs_dir = s.jobs_dir
    job = Job.open(jobs_dir, qj.id) if (jobs_dir / qj.id).is_dir() else Job(jobs_dir / qj.id)
    job.root.mkdir(parents=True, exist_ok=True)
    try:
        run_job(ctx, job, topic=qj.topic, on_stage=lambda st: queue.set_stage(job.id, st))
    except Exception as e:
        retryable = not isinstance(e, (NonRetryable, BudgetExceeded))
        status = queue.fail(job.id, f"{type(e).__name__}: {e}", retryable=retryable)
        ctx.log.error("job_failed_final" if status == "failed" else "job_will_retry", job=job.id, error=str(e))
        if status == "failed":
            tg.send(f"❌ Video {job.id} gagal di tahap {queue.get(job.id).current_stage}:\n{e}")
        return job.id

    out = export_outbox(ctx, job)
    script = job.read_model("script.json", Script)
    qc = job.read_model("qc.json", QCReport)
    cost = ctx.db.job_cost(job.id)
    caption = (f"🎬 Video baru siap: {script.meta.youtube_title}\n"
               f"Durasi {qc.duration:.0f} dtk · biaya ${cost:.3f}\nHook: {script.hook}\n\nFolder: {out}")
    p = s.publish
    if p.mode == "auto" and p.enabled:
        # mode auto: tanpa approval, worker langsung mengunggah (lihat publish_pending)
        queue.set_status(job.id, "approved", stage="done")
        ctx.db.add_event("job_approved", job.id, None, {"auto": True})
        tg.send(caption + "\n\nMode auto: video langsung diunggah.")
        return job.id
    queue.set_status(job.id, "awaiting_approval", stage="done")
    tg.send_for_approval(job.id, caption, out / "video.mp4", out / "cover.jpg")
    ctx.emit("job_ready", job_id=job.id, outbox=str(out))
    return job.id


def decide(ctx: Context, queue: JobQueue, job_id: str, action: str) -> str:
    job = queue.get(job_id)
    if not job:
        raise KeyError(f"Job {job_id} tidak ada di antrian")
    if job.status != "awaiting_approval":
        return job.status
    status = "approved" if action == "approve" else "rejected"
    queue.set_status(job_id, status)
    ctx.db.add_event(f"job_{status}", job_id, None, {})
    # status approved diunggah oleh worker (publish_pending) jika publish.youtube/instagram aktif
    return status


def enqueue_scheduled(ctx: Context, queue: JobQueue) -> str | None:
    if queue.created_today() >= ctx.settings.schedule.max_per_day:
        ctx.log.info("schedule_skip", reason="kuota harian tercapai")
        return None
    job = Job.create(ctx.settings.jobs_dir)
    queue.enqueue(job.id)
    ctx.log.info("job_enqueued", job=job.id)
    return job.id


# ---------------------------------------------------------------- cleanup
def cleanup(ctx: Context, queue: JobQueue, now: datetime | None = None) -> dict[str, int]:
    """Hapus folder job lama, cache lama, dan outbox lama agar disk VPS tidak penuh."""
    s = ctx.settings
    now = now or datetime.now()
    r = s.retention
    protected = {j.id for st in ("awaiting_approval", "approved", "publish_failed", "running")
                 for j in queue.list(st, 1000)}
    removed = {"jobs": 0, "cache": 0, "outbox": 0}

    def old(p: Path, days: int) -> bool:
        return datetime.fromtimestamp(p.stat().st_mtime) < now - timedelta(days=days)

    if s.jobs_dir.exists():
        for d in s.jobs_dir.iterdir():
            if d.is_dir() and d.name not in protected and old(d, r.job_days):
                shutil.rmtree(d, ignore_errors=True)
                removed["jobs"] += 1
    if s.cache_dir.exists():
        for f in s.cache_dir.rglob("*"):
            if f.is_file() and old(f, r.cache_days):
                f.unlink(missing_ok=True)
                removed["cache"] += 1
    if s.outbox_dir.exists():
        for d in s.outbox_dir.iterdir():
            if d.is_dir() and d.name not in protected and old(d, r.keep_final_days):
                shutil.rmtree(d, ignore_errors=True)
                removed["outbox"] += 1
    ctx.log.info("cleanup_done", **removed)
    return removed


# ---------------------------------------------------------------- scheduler + loop
def build_scheduler(ctx: Context, queue: JobQueue, tg: Telegram):
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger

    sc = ctx.settings.schedule
    sched = BackgroundScheduler(timezone=sc.timezone)

    def at(hhmm: str) -> CronTrigger:
        h, m = hhmm.split(":")
        return CronTrigger(hour=int(h), minute=int(m), timezone=sc.timezone)

    if sc.enabled:
        for t in sc.times:
            sched.add_job(enqueue_scheduled, at(t), args=[ctx, queue], id=f"make_{t}", misfire_grace_time=3600,
                          coalesce=True)
    sched.add_job(lambda: tg.send("📊 Ringkasan biaya hari ini\n" + daily_report(ctx.db, 1, ctx.settings.budget.daily_usd)),
                  at(sc.daily_report), id="daily_report", misfire_grace_time=3600)
    sched.add_job(cleanup, at(sc.cleanup), args=[ctx, queue], id="cleanup", misfire_grace_time=3600)
    if ctx.settings.publish.enabled:
        from .publish import refresh_stats
        sched.add_job(refresh_stats, at(ctx.settings.publish.stats_refresh), args=[ctx], id="stats",
                      misfire_grace_time=3600)
    return sched


def start_dashboard(ctx: Context, host: str, port: int):
    import threading

    import uvicorn

    from .web.app import create_app

    server = uvicorn.Server(uvicorn.Config(create_app(ctx), host=host, port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True, name="dashboard")
    t.start()
    ctx.log.info("dashboard_started", url=f"http://{host}:{port}")
    return server


def serve_forever(ctx: Context, stop_after: float | None = None, host: str = "0.0.0.0",
                  port: int | None = 8000) -> None:
    """Loop utama service: dashboard + scheduler + worker + polling approval Telegram."""
    if port:
        start_dashboard(ctx, host, port)
    queue = make_queue(ctx)
    tg = Telegram(log=ctx.log)
    n = queue.recover()
    if n:
        ctx.log.info("jobs_recovered", count=n)
    from .publish import make_publishers, publish_pending
    publishers = make_publishers(ctx)
    for name, pub in publishers.items():
        if not pub.configured:
            ctx.log.warning("publish_not_configured", platform=name)
    sched = build_scheduler(ctx, queue, tg)
    sched.start()
    ctx.log.info("service_started", schedule=ctx.settings.schedule.times, telegram=tg.enabled)
    t0 = time.monotonic()
    try:
        while stop_after is None or time.monotonic() - t0 < stop_after:
            for action, job_id in tg.poll_decisions():
                try:
                    decide(ctx, queue, job_id, action)
                except KeyError:
                    pass
            if publishers:
                publish_pending(ctx, queue, tg, publishers)
            if process_one(ctx, queue, tg) is None:
                time.sleep(ctx.settings.queue.poll_seconds)
    finally:
        sched.shutdown(wait=False)
