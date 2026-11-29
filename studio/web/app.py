"""Dashboard FastAPI: kantor virtual, antrian, preview, approve/reject, run manual, SSE real time."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..context import Context
from ..jobs import Job
from ..models import QCReport, ReviewReport, Script
from ..queue import JobQueue
from . import office

STATIC = Path(__file__).parent / "static"
PREVIEWABLE = {"render/final.mp4", "render/cover.jpg", "audio/narration.wav"}
security = HTTPBasic(auto_error=False)


class RunRequest(BaseModel):
    topic: str | None = None


def create_app(ctx: Context) -> FastAPI:
    app = FastAPI(title="AI Studio", docs_url=None, redoc_url=None)
    s = ctx.settings
    q = s.queue
    queue = JobQueue(ctx.db, q.max_attempts, q.backoff_minutes)
    password = os.environ.get("DASHBOARD_PASSWORD") or None

    def auth(creds: HTTPBasicCredentials | None = Depends(security)) -> None:
        if not password:
            return
        if not creds or not secrets.compare_digest(creds.password.encode(), password.encode()):
            raise HTTPException(401, "Butuh login", headers={"WWW-Authenticate": "Basic"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(auth)])
    def index() -> str:
        return (STATIC / "index.html").read_text(encoding="utf-8")

    @app.get("/api/state", dependencies=[Depends(auth)])
    def state() -> dict:
        last = _last_event_id(ctx)
        return {
            "employees": office.employee_states(ctx.db),
            "stages": office.STAGE_ORDER,
            "stats": office.stats(ctx.db),
            "schedule": {"times": s.schedule.times, "timezone": s.schedule.timezone,
                         "max_per_day": s.schedule.max_per_day, "enabled": s.schedule.enabled},
            "queue": [j.__dict__ for j in queue.list(limit=20)],
            "pending": [j.__dict__ for j in queue.list("awaiting_approval", 20)],
            "brand": {"name": s.brand.name, "accent": s.brand.colors.accent, "primary": s.brand.colors.primary},
            "last_event_id": last or 0,
        }

    @app.get("/api/jobs/{job_id}", dependencies=[Depends(auth)])
    def job_detail(job_id: str) -> dict:
        job = _open(s.jobs_dir, job_id)
        out: dict = {"id": job.id, "queue": (queue.get(job_id).__dict__ if queue.get(job_id) else None),
                     "files": sorted(p for p in PREVIEWABLE if job.exists(p))}
        if job.exists("script.json"):
            sc = job.read_model("script.json", Script)
            out["script"] = {"hook": sc.hook, "format": sc.format, "title": sc.meta.youtube_title,
                             "scenes": [x.narration for x in sc.scenes], "hashtags": sc.meta.hashtags}
        if job.exists("review.json"):
            rv = job.read_model("review.json", ReviewReport)
            out["review"] = {"passed": rv.passed, "rounds": [r.average for r in rv.rounds],
                             "issues": rv.rounds[-1].verdict.issues if rv.rounds else []}
        for name in ("qc.json", "qc_failed.json"):
            if job.exists(name):
                out["qc"] = job.read_model(name, QCReport).model_dump()
        out["cost"] = round(ctx.db.job_cost(job_id), 4)
        from ..publish import publications
        out["publications"] = [{k: p[k] for k in ("platform", "url", "views")} for p in publications(ctx, job_id)]
        return out

    @app.get("/media/{job_id}/{path:path}", dependencies=[Depends(auth)])
    def media(job_id: str, path: str) -> FileResponse:
        if path not in PREVIEWABLE:
            raise HTTPException(404)
        job = _open(s.jobs_dir, job_id)
        f = job.root / path
        if not f.exists():
            raise HTTPException(404)
        return FileResponse(f)

    @app.post("/api/jobs/{job_id}/{action}", dependencies=[Depends(auth)])
    def decide_route(job_id: str, action: str) -> dict:
        from ..service import decide
        if action not in ("approve", "reject"):
            raise HTTPException(400)
        try:
            return {"status": decide(ctx, queue, job_id, action)}
        except KeyError:
            raise HTTPException(404)

    @app.post("/api/run", dependencies=[Depends(auth)])
    def run_manual(req: RunRequest) -> dict:
        job = Job.create(s.jobs_dir)
        queue.enqueue(job.id, (req.topic or "").strip() or None)
        return {"job_id": job.id}

    @app.get("/api/events", dependencies=[Depends(auth)])
    async def events(request: Request, after: int = 0) -> StreamingResponse:
        async def gen():
            last = after or _last_event_id(ctx)
            yield "retry: 3000\n\n"
            while not await request.is_disconnected():
                rows = await asyncio.to_thread(ctx.db.events, last, 100)
                for ev in rows:
                    last = ev["id"]
                    yield f"id: {ev['id']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                if not rows:
                    yield ": ping\n\n"
                await asyncio.sleep(1.0)
        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


def _last_event_id(ctx: Context) -> int:
    with ctx.db.conn() as c:
        return c.execute("SELECT COALESCE(MAX(id),0) FROM events").fetchone()[0]


def _open(jobs_dir: Path, job_id: str) -> Job:
    if "/" in job_id or ".." in job_id:
        raise HTTPException(400)
    try:
        return Job.open(jobs_dir, job_id)
    except FileNotFoundError:
        raise HTTPException(404)
