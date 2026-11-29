from studio.models import Idea, IdeaBatch, Script
from studio.providers.llm import router
from studio.providers.llm.fake import SAMPLE_IDEAS, SAMPLE_SCRIPT, FakeProvider
from studio.stages import idea, script


def test_duplicate_detection():
    hist = ["Gurita punya tiga jantung dan darah biru"]
    assert idea.is_duplicate("Gurita punya 3 jantung & darah biru", hist)
    assert idea.is_duplicate("gurita punya tiga jantung", hist)
    assert not idea.is_duplicate("Madu tidak pernah basi", hist)


def test_preferred_category_rotates():
    cats = ["sains", "hewan", "sejarah"]
    assert idea.preferred_category(cats, {"sains": 2, "hewan": 1}) == "sejarah"
    assert idea.preferred_category(cats, {}) == "sains"


def test_idea_stage_skips_used_topic(ctx, job):
    ctx.db.add_topic("old", SAMPLE_IDEAS.ideas[0].topic, "hewan")
    sctx = ctx.for_stage(job.id, "idea")
    chosen = idea.run(sctx, job)
    assert chosen.topic == "Madu tidak pernah basi"
    assert job.read_model("idea.json", Idea).topic == chosen.topic
    assert ctx.db.recent_topics()[0] == chosen.topic


def test_idea_manual_topic(ctx, job):
    chosen = idea.run(ctx.for_stage(job.id, "idea"), job, topic="Kenapa langit biru")
    assert chosen.topic == "Kenapa langit biru"


def test_script_stage_revises_when_too_short(ctx, job):
    short = SAMPLE_SCRIPT.model_copy(deep=True)
    short.scenes = short.scenes[:4]
    fake = FakeProvider({Script: [short, SAMPLE_SCRIPT]})
    router.register(fake)
    idea.run(ctx.for_stage(job.id, "idea"), job, topic="Gurita")
    result = script.run(ctx.for_stage(job.id, "script"), job)
    assert len(fake.calls) == 2
    assert "terlalu pendek" in fake.calls[1]["prompt"]
    assert len(result.scenes) == len(SAMPLE_SCRIPT.scenes)


def test_script_clean_hashtags():
    s = SAMPLE_SCRIPT.model_copy(deep=True)
    s.meta.hashtags = ["fakta unik", "#FaktaUnik", "#gurita"]
    out = script.clean(s)
    assert out.meta.hashtags[0] == "#shorts"
    assert "#faktaunik" in out.meta.hashtags and "#FaktaUnik" not in out.meta.hashtags


def test_sample_script_is_valid_length(settings):
    lo, hi = settings.video.target_words
    assert script.validate(SAMPLE_SCRIPT, lo - 30, hi) == []
