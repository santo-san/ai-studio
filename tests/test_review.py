import pytest

from studio.models import ReviewReport, ReviewScores, ReviewVerdict, Script
from studio.providers.llm import router
from studio.providers.llm.fake import SAMPLE_REVIEW, SAMPLE_SCRIPT, FakeProvider
from studio.stages import review


def verdict(score, issues=("Adegan 4 klaim kurang tepat",), best=0):
    return ReviewVerdict(scores=ReviewScores(fact_accuracy=score, clarity=score, policy_safety=score,
                                             hook_strength=score, readability=score, brand_consistency=score),
                         issues=list(issues), suggestions=["Perjelas"], best_hook_index=best, fact_check_notes="-")


def setup(job):
    job.write_model("script.json", SAMPLE_SCRIPT)


def test_passes_rules():
    assert review.passes(verdict(8), 7.5, 6)
    v = verdict(9)
    v.scores.fact_accuracy = 5
    assert not review.passes(v, 7.5, 6)  # satu aspek di bawah minimum


def test_review_passes_first_round(ctx, job):
    setup(job)
    rep = review.run(ctx.for_stage(job.id, "review"), job)
    assert rep.passed and len(rep.rounds) == 1
    assert job.read_model("review.json", ReviewReport).passed
    assert ctx.db.best_hooks() == [SAMPLE_SCRIPT.hook_variants[0]]


def test_review_revises_until_pass(ctx, job):
    setup(job)
    revised = SAMPLE_SCRIPT.model_copy(deep=True)
    revised.scenes[3].narration = "Darahnya biru karena mengandung hemosianin yang berbasis tembaga."
    fake = FakeProvider({ReviewVerdict: [verdict(5), SAMPLE_REVIEW], Script: [revised]})
    router.register(fake)
    rep = review.run(ctx.for_stage(job.id, "review"), job)
    assert rep.passed and len(rep.rounds) == 2
    assert [c["schema"] for c in fake.calls] == ["ReviewVerdict", "Script", "ReviewVerdict"]
    assert "Adegan 4" in fake.calls[1]["prompt"]
    assert "hemosianin" in job.read_model("script.json", Script).scenes[3].narration


def test_review_stops_after_max_revisions(ctx, job):
    setup(job)
    router.register(FakeProvider({ReviewVerdict: [verdict(4)]}))
    with pytest.raises(RuntimeError, match="tidak lolos review"):
        review.run(ctx.for_stage(job.id, "review"), job)
    assert job.exists("review_failed.json") and not job.exists("review.json")
    rep = job.read_model("review_failed.json", ReviewReport)
    assert len(rep.rounds) == ctx.settings.review.max_revisions + 1


def test_review_continue_mode(ctx, job):
    setup(job)
    ctx.settings.review.on_fail = "continue"
    router.register(FakeProvider({ReviewVerdict: [verdict(4)]}))
    rep = review.run(ctx.for_stage(job.id, "review"), job)
    assert not rep.passed and job.exists("review.json")


def test_best_hook_applied(ctx, job):
    setup(job)
    router.register(FakeProvider({ReviewVerdict: [verdict(9, issues=(), best=2)]}))
    review.run(ctx.for_stage(job.id, "review"), job)
    s = job.read_model("script.json", Script)
    assert s.hook == SAMPLE_SCRIPT.hook_variants[2]
    assert s.scenes[0].narration.startswith(SAMPLE_SCRIPT.hook_variants[2])
