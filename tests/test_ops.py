import json
import os
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx

from studio.errors import NonRetryable
from studio.jobs import Job
from studio.notify import Telegram
from studio.providers.llm.fake import SAMPLE_SCRIPT
from studio import service
from studio.queue import JobQueue


@pytest.fixture
def queue(ctx):
    return JobQueue(ctx.db, max_attempts=3, backoff_minutes=5)


class TGStub:
    def __init__(self):
        self.sent, self.approvals = [], []
        self.enabled = True

    def send(self, text):
        self.sent.append(text)

    def send_for_approval(self, job_id, caption, video, cover):
        self.approvals.append((job_id, caption, video))

    def poll_decisions(self):
        return []


def test_queue_claim_fail_backoff_and_recover(queue):
    queue.enqueue("a")
    j = queue.claim_next()
    assert j.id == "a" and j.status == "running" and j.attempts == 1
    assert queue.claim_next() is None
    now = datetime.now(timezone.utc)
    assert queue.fail("a", "network", now=now) == "queued"
    assert queue.claim_next(now) is None                      # belum waktunya
    assert queue.claim_next(now + timedelta(minutes=6)).id == "a"
    queue.fail("a", "x", now=now)
    queue.claim_next(now + timedelta(hours=1))
    assert queue.fail("a", "x", now=now) == "failed"          # percobaan ke-3
    queue.enqueue("b")
    queue.claim_next()
    assert queue.recover() == 1 and queue.get("b").status == "queued"


def test_non_retryable_fails_immediately(queue):
    queue.enqueue("c")
    queue.claim_next()
    assert queue.fail("c", "qc", retryable=False) == "failed"


def test_process_one_success_exports_outbox(small_settings, monkeypatch):
    from studio.context import Context
    ctx = Context.create(small_settings)
    q = service.make_queue(ctx)
    job = Job.create(small_settings.jobs_dir)
    q.enqueue(job.id)

    def fake_run(ctx, job, topic=None, on_stage=None, **kw):
        on_stage("render")
        job.write_model("script.json", SAMPLE_SCRIPT)
        (job.root / "render").mkdir(exist_ok=True)
        (job.root / "render/final.mp4").write_bytes(b"video")
        (job.root / "render/cover.jpg").write_bytes(b"jpg")
        from studio.models import QCReport
        job.write_model("qc.json", QCReport(passed=True, checks=[], duration=42))

    monkeypatch.setattr(service, "run_job", fake_run)
    tg = TGStub()
    assert service.process_one(ctx, q, tg) == job.id
    assert q.get(job.id).status == "awaiting_approval"
    out = small_settings.outbox_dir / job.id
    assert (out / "video.mp4").read_bytes() == b"video"
    cap = (out / "caption.txt").read_text()
    assert SAMPLE_SCRIPT.meta.youtube_title in cap and "#shorts" in cap and "AI" in cap
    assert tg.approvals and tg.approvals[0][0] == job.id
    assert service.decide(ctx, q, job.id, "approve") == "approved"
    assert service.decide(ctx, q, job.id, "reject") == "approved"  # keputusan tidak bisa ditimpa


def test_process_one_failure_paths(ctx, monkeypatch):
    q = service.make_queue(ctx)
    tg = TGStub()
    job = Job.create(ctx.settings.jobs_dir)
    q.enqueue(job.id)
    monkeypatch.setattr(service, "run_job", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("timeout")))
    service.process_one(ctx, q, tg)
    assert q.get(job.id).status == "queued" and not tg.sent
    with ctx.db.conn() as c:
        c.execute("UPDATE jobs SET next_attempt_at=NULL, status='queued'")
    monkeypatch.setattr(service, "run_job", lambda *a, **k: (_ for _ in ()).throw(NonRetryable("QC gagal")))
    service.process_one(ctx, q, tg)
    assert q.get(job.id).status == "failed" and "QC gagal" in tg.sent[0]


def test_enqueue_respects_daily_quota(ctx):
    q = service.make_queue(ctx)
    ctx.settings.schedule.max_per_day = 2
    assert service.enqueue_scheduled(ctx, q)
    assert service.enqueue_scheduled(ctx, q)
    assert service.enqueue_scheduled(ctx, q) is None


def test_cleanup_keeps_pending(ctx):
    q = service.make_queue(ctx)
    s = ctx.settings
    old = Job.create(s.jobs_dir)
    pending = Job.create(s.jobs_dir)
    fresh = Job.create(s.jobs_dir)
    q.enqueue(pending.id)
    q.set_status(pending.id, "awaiting_approval")
    cache_file = s.cache_dir / "pexels" / "x.mp4"
    cache_file.parent.mkdir(parents=True)
    cache_file.write_bytes(b"x")
    past = time.time() - 90 * 86400
    for p in (old.root, pending.root, cache_file):
        os.utime(p, (past, past))
    removed = service.cleanup(ctx, q)
    assert removed["jobs"] == 1 and removed["cache"] == 1
    assert not old.root.exists() and pending.root.exists() and fresh.root.exists()


@respx.mock
def test_telegram_approval_flow(tmp_path):
    base = "https://api.telegram.org/botTOKEN123"
    sent = respx.post(f"{base}/sendVideo").mock(return_value=httpx.Response(200, json={"ok": True, "result": {}}))
    respx.post(f"{base}/getUpdates").mock(return_value=httpx.Response(200, json={"ok": True, "result": [
        {"update_id": 5, "callback_query": {"id": "cb1", "data": "approve:job1", "message": {"chat": {"id": 42}}}},
        {"update_id": 6, "callback_query": {"id": "cb2", "data": "approve:job2", "message": {"chat": {"id": 999}}}},
    ]}))
    respx.post(f"{base}/answerCallbackQuery").mock(return_value=httpx.Response(200, json={"ok": True, "result": True}))
    tg = Telegram(token="TOKEN123", chat_id="42")
    v = tmp_path / "v.mp4"
    v.write_bytes(b"0" * 10)
    tg.send_for_approval("job1", "caption", v, None)
    assert sent.called
    body = sent.calls[0].request.content
    assert b"approve:job1" in body
    assert tg.poll_decisions() == [("approve", "job1")]  # chat lain diabaikan
    assert tg.offset == 7


def test_telegram_disabled_is_silent():
    tg = Telegram(token=None, chat_id=None)
    assert not tg.enabled
    tg.send("halo")
    assert tg.poll_decisions() == []


def test_scheduler_jobs(ctx):
    q = service.make_queue(ctx)
    sched = service.build_scheduler(ctx, q, TGStub())
    ids = {j.id for j in sched.get_jobs()}
    assert {"make_07:00", "make_17:00", "daily_report", "cleanup"} <= ids
