import shutil
from pathlib import Path

import pytest

from studio.config import ROOT, load_settings
from studio.context import Context, configure_logging
from studio.jobs import Job
from studio.providers import factory
from studio.providers.llm import router


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "PEXELS_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.delenv("STUDIO_CONFIG", raising=False)
    configure_logging()
    monkeypatch.setattr(router, "sleep", lambda s: None)  # jangan benar-benar menunggu saat rate limit
    router.reset()
    factory.reset()
    yield
    router.reset()
    factory.reset()


@pytest.fixture
def settings(tmp_path):
    s = load_settings(ROOT / "config" / "config.example.yaml")
    s.paths.data_dir = str(tmp_path / "data")
    s.publish.outbox_dir = str(tmp_path / "outbox")
    for t in s.llm.tasks.values():
        t.provider = "fake"
    s.tts.provider = "fake"
    s.visual.provider = "placeholder"
    s.music.enabled = False
    return s


@pytest.fixture
def small_settings(settings):
    """Resolusi kecil supaya test render nyata cepat."""
    settings.video.width, settings.video.height = 270, 480
    settings.video.min_seconds = 5
    return settings


@pytest.fixture
def ctx(settings):
    return Context.create(settings)


@pytest.fixture
def job(settings):
    return Job.create(settings.jobs_dir)


requires_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg tidak terpasang")
