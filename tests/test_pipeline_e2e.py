"""Render nyata dengan semua layanan dipalsukan (tanpa internet, tanpa API key)."""

import subprocess

import pytest

from studio.jobs import Job
from studio.models import QCReport
from studio.pipeline import run_job
from tests.conftest import requires_ffmpeg

pytestmark = [requires_ffmpeg, pytest.mark.ffmpeg]


@pytest.fixture
def music(small_settings, tmp_path):
    d = tmp_path / "music"
    d.mkdir()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=330:d=5", str(d / "bed.mp3")],
                   check=True)
    small_settings.music.dir = str(d)
    small_settings.music.enabled = True
    return d


def test_run_once_produces_valid_mp4(small_settings, music):
    from studio.context import Context
    ctx = Context.create(small_settings)
    job = Job.create(small_settings.jobs_dir)
    run_job(ctx, job)
    report = job.read_model("qc.json", QCReport)
    assert report.passed
    assert (job.root / "render/final.mp4").stat().st_size > 10_000
    assert (job.root / "render/cover.jpg").exists()
    types = [e["type"] for e in ctx.db.events() if e["job_id"] == job.id]
    assert types.count("job_started") == 8 and types.count("job_done") == 8

    # resume: semua tahap dilewati; force ulang dari subtitle hanya mengulang tahap sesudahnya
    before = len(ctx.db.events())
    run_job(ctx, job)
    assert len(ctx.db.events()) == before
    run_job(ctx, job, force={"subtitle"})
    stages = [e["stage"] for e in ctx.db.events()[before:] if e["type"] == "job_started"]
    assert stages == ["subtitle", "visual", "render", "qc"]
