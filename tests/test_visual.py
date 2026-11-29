import httpx
import pytest
import respx

from studio.models import SceneTiming, VisualPlan, VoiceResult
from studio.providers import factory
from studio.providers.llm.fake import SAMPLE_SCRIPT
from studio.providers.visual.base import VisualAsset
from studio.providers.visual.pexels import API, PexelsProvider, choose_file
from studio.stages import visual


def test_choose_file_prefers_smallest_full_hd_portrait():
    files = [
        {"id": 1, "file_type": "video/mp4", "width": 2160, "height": 3840, "link": "a"},
        {"id": 2, "file_type": "video/mp4", "width": 1080, "height": 1920, "link": "b"},
        {"id": 3, "file_type": "video/mp4", "width": 1920, "height": 1080, "link": "c"},
        {"id": 4, "file_type": "video/mp4", "width": 720, "height": 1280, "link": "d"},
    ]
    assert choose_file(files)["id"] == 2
    assert choose_file(files[3:])["id"] == 4


@respx.mock
def test_pexels_fetch_downloads_and_caches(tmp_path):
    respx.get(API).mock(return_value=httpx.Response(200, json={"videos": [
        {"id": 11, "duration": 2, "url": "https://pexels.com/v/11", "user": {"name": "A"},
         "video_files": [{"id": 1, "file_type": "video/mp4", "width": 1080, "height": 1920, "link": "https://cdn/x11.mp4"}]},
        {"id": 12, "duration": 9, "url": "https://pexels.com/v/12", "user": {"name": "B"},
         "video_files": [{"id": 2, "file_type": "video/mp4", "width": 1080, "height": 1920, "link": "https://cdn/x12.mp4"}]},
    ]}))
    dl = respx.get(url__regex=r"https://cdn/.*").mock(return_value=httpx.Response(200, content=b"mp4data"))
    p = PexelsProvider(api_key="test-key")
    out = p.fetch("octopus", count=2, min_duration=4, exclude=set(), cache_dir=tmp_path)
    assert [a.asset_id for a in out] == ["pexels:12", "pexels:11"]  # durasi cukup didahulukan
    assert out[0].credit.author == "B" and out[0].path.read_bytes() == b"mp4data"
    assert respx.calls[0].request.headers["Authorization"] == "test-key"
    p.fetch("octopus", count=2, min_duration=4, exclude=set(), cache_dir=tmp_path)
    assert dl.call_count == 2  # file kedua kali diambil dari cache


def _voice(total=20.0, n=3):
    step = total / n
    scenes = [SceneTiming(index=i, start=i * step, end=(i + 1) * step - .1) for i in range(n)]
    return VoiceResult(provider="f", voice="v", rate="+0%", duration=total, scenes=scenes, words=[])


def test_plan_slots_cover_timeline_exactly():
    v = _voice(20.0)
    slots = visual.plan_slots(v, 21.2, 3.0, 30)
    assert slots[0][1] == 0
    assert sum(d for _, _, d in slots) == pytest.approx(21.2, abs=1 / 30)
    assert all(1.5 <= d <= 4.5 for _, _, d in slots)
    for (_, s1, d1), (_, s2, _) in zip(slots, slots[1:]):
        assert s1 + d1 == pytest.approx(s2, abs=1e-3)


class StubProvider:
    name = "stub"

    def __init__(self, fail=False):
        self.fail = fail
        self.queries = []

    def fetch(self, query, *, count, min_duration, exclude, cache_dir):
        self.queries.append(query)
        if self.fail:
            raise RuntimeError("down")
        return [VisualAsset(path=cache_dir / f"{query}-{i}.mp4", kind="video", duration=10,
                            asset_id=f"stub:{query}:{i}") for i in range(min(count, 1))]


def test_visual_stage_reuses_and_falls_back(ctx, job, settings):
    job.write_model("script.json", SAMPLE_SCRIPT)
    job.write_model("audio/voice.json", _voice(30.0, len(SAMPLE_SCRIPT.scenes)))
    settings.visual.provider = "stub"
    factory.override("visual", "stub", StubProvider())
    plan = visual.run(ctx.for_stage(job.id, "visual"), job)
    assert isinstance(plan, VisualPlan) and plan.shots
    assert {s.scene for s in plan.shots} == set(range(len(SAMPLE_SCRIPT.scenes)))

    factory.override("visual", "stub", StubProvider(fail=True))
    factory.override("visual", "placeholder", StubProvider())
    plan2 = visual.run(ctx.for_stage(job.id, "visual"), job)
    assert len(plan2.shots) == len(plan.shots)
