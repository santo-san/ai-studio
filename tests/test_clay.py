import subprocess
from pathlib import Path

import pytest

from studio.jobs import Job
from studio.models import QCReport, SceneTiming, VisualPlan, VoiceResult
from studio.pipeline import run_job
from studio.providers import factory
from studio.providers.llm.fake import SAMPLE_SCRIPT
from studio.providers.visual.base import VisualAsset
from studio.providers.visual.clay import ClayImageProvider, build_prompt
from studio.stages import visual
from tests.conftest import requires_ffmpeg


class FakeClay:
    name = "clay"

    def __init__(self, fail_scenes=(), make_png=False):
        self.prompts = []
        self.fail_scenes = set(fail_scenes)
        self.make_png = make_png

    def generate(self, prompt, cache_dir, *, with_mascot_reference=False):
        n = len(self.prompts)
        self.prompts.append(prompt)
        if n in self.fail_scenes:
            raise RuntimeError("safety filter")
        p = Path(cache_dir) / "clay" / f"img{n}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        if self.make_png:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                            f"color=c=0x{(n * 40) % 255:02X}A060:s=540x960", "-frames:v", "1", str(p)], check=True)
        else:
            p.write_bytes(b"png")
        return VisualAsset(path=p, kind="image", duration=None, asset_id=f"clay:{n}"), False


def _voice(n):
    return VoiceResult(provider="f", voice="v", rate="+0%", duration=n * 5.0,
                       scenes=[SceneTiming(index=i, start=i * 5.0, end=i * 5.0 + 4.9) for i in range(n)], words=[])


def test_group_and_modes():
    assert visual.clay_scenes("pexels", 6) == []
    assert visual.clay_scenes("hybrid", 6) == [0, 5]
    g = visual.group_scenes(list(range(8)), 6)
    assert len(set(g.values())) == 6 and g[0] == 0 and g[7] == 5
    assert visual.group_scenes([0, 3], 6) == {0: 0, 3: 1}


def test_prompt_contains_style_and_rules(settings):
    p = build_prompt(settings.brand.clay_style.style_prompt, "an octopus", settings.brand.clay_style.mascot)
    assert "claymation" in p and "Kilo" in p and "No text" in p


def test_clay_mode_uses_images_and_records_cost(ctx, job, settings):
    settings.visual.mode = "clay"
    fake = FakeClay()
    factory.override("visual", "clay", fake)
    job.write_model("script.json", SAMPLE_SCRIPT)
    job.write_model("audio/voice.json", _voice(len(SAMPLE_SCRIPT.scenes)))
    plan = visual.run(ctx.for_stage(job.id, "visual"), job)
    assert all(sh.kind == "image" for sh in plan.shots)
    assert len(fake.prompts) == min(len(SAMPLE_SCRIPT.scenes), settings.visual.clay.max_images_per_video)
    assert "Kilo" in fake.prompts[0]  # maskot di adegan hook
    assert ctx.db.spent_this_month("clay") == pytest.approx(len(fake.prompts) * settings.visual.clay.usd_per_image)


def test_clay_budget_exhausted_falls_back(ctx, job, settings):
    settings.visual.mode = "clay"
    settings.visual.clay.monthly_budget_idr = 1000  # ~ $0.06
    fake = FakeClay()
    factory.override("visual", "clay", fake)
    job.write_model("script.json", SAMPLE_SCRIPT)
    job.write_model("audio/voice.json", _voice(len(SAMPLE_SCRIPT.scenes)))
    plan = visual.run(ctx.for_stage(job.id, "visual"), job)
    assert not fake.prompts and all(sh.kind == "video" for sh in plan.shots)
    assert any(e["type"] == "budget_notice" for e in ctx.db.events())


def test_hybrid_with_failed_generation(ctx, job, settings):
    settings.visual.mode = "hybrid"
    factory.override("visual", "clay", FakeClay(fail_scenes={0}))
    job.write_model("script.json", SAMPLE_SCRIPT)
    job.write_model("audio/voice.json", _voice(len(SAMPLE_SCRIPT.scenes)))
    plan = visual.run(ctx.for_stage(job.id, "visual"), job)
    kinds = {sh.scene: sh.kind for sh in plan.shots}
    last = len(SAMPLE_SCRIPT.scenes) - 1
    assert kinds[0] == "video" and kinds[last] == "image"


def test_clay_provider_caches(tmp_path):
    class Img:
        image_bytes = b"PNGDATA"

    calls = []

    class Models:
        def generate_images(self, **kw):
            calls.append(kw)
            return type("R", (), {"generated_images": [type("G", (), {"image": Img()})()]})()

    p = ClayImageProvider("imagen-4.0-fast-generate-001", client=type("C", (), {"models": Models()})())
    a, cached = p.generate("prompt", tmp_path)
    assert not cached and a.path.read_bytes() == b"PNGDATA" and a.kind == "image"
    assert calls[0]["config"].aspect_ratio == "9:16"
    _, cached2 = p.generate("prompt", tmp_path)
    assert cached2 and len(calls) == 1


@requires_ffmpeg
@pytest.mark.ffmpeg
def test_e2e_clay_render(small_settings):
    from studio.context import Context
    small_settings.visual.mode = "clay"
    factory.override("visual", "clay", FakeClay(make_png=True))
    ctx = Context.create(small_settings)
    job = Job.create(small_settings.jobs_dir)
    run_job(ctx, job)
    assert job.read_model("qc.json", QCReport).passed
