"""Dashboard kantor virtual: status karyawan dari event + endpoint API (tanpa jaringan)."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from studio.jobs import Job
from studio.providers.llm.fake import SAMPLE_SCRIPT
from studio.service import make_queue
from studio.web import office
from studio.web.app import create_app


@pytest.fixture
def client(ctx, monkeypatch):
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    return TestClient(create_app(ctx))


def test_employee_states_follow_events(ctx):
    db = ctx.db
    db.add_event("job_started", "j1", "idea", {})
    db.add_event("job_progress", "j1", "idea", {"pct": 40, "message": "mencari ide"})
    st = office.employee_states(db)
    assert st["idea"]["status"] == "working" and st["idea"]["progress"] == 40
    assert st["script"]["status"] == "idle"

    db.add_event("job_done", "j1", "idea", {"seconds": 3})
    assert office.employee_states(db)["idea"]["status"] == "handoff"  # baru selesai -> serahkan berkas
    db.add_event("job_started", "j1", "script", {})
    st = office.employee_states(db)
    assert st["idea"]["status"] == "idle" and st["script"]["status"] == "working"

    db.add_event("llm_call", "j1", "script", {"provider": "gemini", "model": "flash"})
    db.add_event("job_failed", "j1", "script", {"error": "rate limit"})
    st = office.employee_states(db)
    assert st["script"]["status"] == "error" and "rate limit" in st["script"]["task"]
    assert st["script"]["model"] == "gemini/flash"
    assert st["consultant_gemini"]["status"] == "done"

    db.add_event("job_done", "j1", "qc", {})
    db.add_event("job_ready", "j1", None, {"job_id": "j1"})
    st = office.employee_states(db)
    assert st["qc"]["status"] == "handoff" and st["publish"]["status"] == "waiting"


def test_handoff_expires(ctx, monkeypatch):
    ctx.db.add_event("job_done", "j1", "voice", {})
    later = datetime.now(timezone.utc) + timedelta(seconds=30)

    class FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return later

    monkeypatch.setattr(office, "datetime", FakeDT)
    assert office.employee_states(ctx.db)["voice"]["status"] == "idle"


def test_state_endpoint(client, ctx):
    ctx.db.add_event("job_started", "j1", "render", {})
    r = client.get("/api/state")
    assert r.status_code == 200
    data = r.json()
    assert data["stages"] == office.STAGE_ORDER
    assert data["employees"]["render"]["status"] == "working"
    assert set(data["stats"]) >= {"videos_made", "cost_today", "uploaded", "pending_approval"}
    assert data["last_event_id"] >= 1
    assert client.get("/").status_code == 200
    assert client.get("/static/office.js").status_code == 200


def test_run_job_detail_media_and_approval(client, ctx, settings):
    r = client.post("/api/run", json={"topic": "  gurita  "})
    job_id = r.json()["job_id"]
    q = make_queue(ctx)
    assert q.get(job_id).topic == "gurita"

    job = Job.open(settings.jobs_dir, job_id)
    job.write_model("script.json", SAMPLE_SCRIPT)
    (job.root / "render").mkdir()
    (job.root / "render/final.mp4").write_bytes(b"video")
    (job.root / "secret.txt").write_text("x")
    d = client.get(f"/api/jobs/{job_id}").json()
    assert d["script"]["hook"] == SAMPLE_SCRIPT.hook and d["files"] == ["render/final.mp4"]

    assert client.get(f"/media/{job_id}/render/final.mp4").content == b"video"
    assert client.get(f"/media/{job_id}/secret.txt").status_code == 404  # hanya file whitelist
    assert client.get(f"/media/{job_id}/render/cover.jpg").status_code == 404
    assert client.get("/api/jobs/tidak-ada").status_code == 404
    assert client.get("/media/..%2F..%2Fetc/render/final.mp4").status_code in (400, 404, 405)
    assert client.get("/api/jobs/..").status_code in (400, 404)

    assert client.post(f"/api/jobs/{job_id}/approve").json()["status"] == "queued"  # belum menunggu approval
    q.set_status(job_id, "awaiting_approval")
    assert client.post(f"/api/jobs/{job_id}/hapus").status_code == 400
    assert client.post(f"/api/jobs/{job_id}/reject").json()["status"] == "rejected"
    assert client.post("/api/jobs/tidak-ada/approve").status_code == 404
    assert office.employee_states(ctx.db)["publish"]["task"] == "Ditolak"


def test_password_protection(ctx, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "rahasia")
    c = TestClient(create_app(ctx))
    assert c.get("/api/state").status_code == 401
    assert c.get("/api/state", auth=("admin", "salah")).status_code == 401
    assert c.get("/api/state", auth=("admin", "rahasia")).status_code == 200
