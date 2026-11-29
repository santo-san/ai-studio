"""Menjalankan tahap-tahap berurutan. Tahap yang outputnya sudah ada dilewati (resume)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from .context import Context
from .jobs import Job
from .stages import idea, qc, render, review, script, subtitle, visual, voice


@dataclass(frozen=True)
class Stage:
    name: str
    output: str
    run: Callable
    employee: str  # nama "karyawan" di kantor virtual (milestone 6)


STAGES: list[Stage] = [
    Stage(idea.NAME, idea.OUTPUT, idea.run, "Riset Tren & Ide"),
    Stage(script.NAME, script.OUTPUT, script.run, "Penulis Naskah"),
    Stage(review.NAME, review.OUTPUT, review.run, "Editor/Reviewer"),
    Stage(voice.NAME, voice.OUTPUT, voice.run, "Pengisi Suara"),
    Stage(subtitle.NAME, subtitle.OUTPUT, subtitle.run, "Desainer Subtitle"),
    Stage(visual.NAME, visual.OUTPUT, visual.run, "Desainer Visual"),
    Stage(render.NAME, render.OUTPUT, render.run, "Video Editor"),
    Stage(qc.NAME, qc.OUTPUT, qc.run, "QC"),
]
STAGE_NAMES = [s.name for s in STAGES]


def get_stage(name: str) -> Stage:
    for s in STAGES:
        if s.name == name:
            return s
    raise KeyError(f"Tahap tidak dikenal: {name}. Pilihan: {', '.join(STAGE_NAMES)}")


def downstream(name: str) -> list[str]:
    i = STAGE_NAMES.index(name)
    return STAGE_NAMES[i:]


def run_stage(ctx: Context, job: Job, stage: Stage, **kwargs) -> None:
    sctx = ctx.for_stage(job.id, stage.name)
    sctx.emit("job_started", employee=stage.employee)
    t0 = time.monotonic()
    try:
        stage.run(sctx, job, **kwargs)
    except Exception as e:
        sctx.emit("job_failed", employee=stage.employee, error=f"{type(e).__name__}: {e}")
        raise
    sctx.emit("job_done", employee=stage.employee, seconds=round(time.monotonic() - t0, 1),
              output=stage.output)


def run_job(ctx: Context, job: Job, *, force: set[str] | None = None, topic: str | None = None,
            until: str | None = None, on_stage: Callable[[str], None] | None = None) -> Job:
    force = set(force or ())
    # memaksa ulang satu tahap berarti tahap sesudahnya juga harus diulang
    for f in list(force):
        force.update(downstream(f))
    for stage in STAGES:
        if job.exists(stage.output) and stage.name not in force:
            ctx.log.info("stage_skipped", job=job.id, stage=stage.name, reason="output sudah ada")
        else:
            kwargs = {"topic": topic} if stage.name == "idea" else {}
            if on_stage:
                on_stage(stage.name)
            run_stage(ctx, job, stage, **kwargs)
        if until and stage.name == until:
            break
    return job
