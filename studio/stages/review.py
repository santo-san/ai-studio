"""Tahap 3 — Review kualitas: LLM kedua menilai fakta, kejelasan, kebijakan, dan aspek kreatif.

Jika skor di bawah ambang, naskah direvisi penulis (tugas `script`) maksimal `review.max_revisions` kali.
"""

from __future__ import annotations

from ..context import Context
from ..errors import NonRetryable
from ..jobs import Job
from ..models import Idea, ReviewReport, ReviewRound, ReviewVerdict, Script
from ..providers.llm import router
from . import script as script_stage

NAME = "review"
OUTPUT = "review.json"

SYSTEM = ("Kamu editor senior & pemeriksa fakta untuk konten edukatif video pendek. "
          "Kamu teliti, jujur, dan tidak ragu memberi skor rendah jika ada fakta yang meragukan.")


def passes(v: ReviewVerdict, avg_min: float, each_min: float) -> bool:
    return v.scores.average() >= avg_min and min(v.scores.values()) >= each_min


def apply_best_hook(script: Script, v: ReviewVerdict) -> Script:
    """Pakai hook terbaik pilihan editor sebagai kalimat pembuka adegan 1."""
    i = v.best_hook_index
    if 0 <= i < len(script.hook_variants):
        best = script.hook_variants[i].strip()
        if best and best != script.hook and script.scenes:
            old = script.hook.strip()
            first = script.scenes[0].narration
            script.scenes[0].narration = first.replace(old, best, 1) if old and old in first else first
            if old in first:
                script.hook = best
    return script


def run(ctx: Context, job: Job) -> ReviewReport:
    s = ctx.settings
    cfg = s.review
    script = job.read_model("script.json", Script)
    reviewer = s.llm.task(NAME)
    if not cfg.enabled:
        report = ReviewReport(passed=True, rounds=[], reviewer="nonaktif",
                              threshold_avg=cfg.threshold_avg, threshold_min=cfg.threshold_min)
        job.write_model(OUTPUT, report)
        return report
    if reviewer.provider == s.llm.task("script").provider and reviewer.model == s.llm.task("script").model:
        ctx.log.warning("reviewer_same_as_writer", model=reviewer.model)

    rounds: list[ReviewRound] = []
    for rnd in range(cfg.max_revisions + 1):
        ctx.progress(100 * rnd / (cfg.max_revisions + 1), f"Review putaran {rnd + 1}")
        prompt = s.prompt("review").format(channel_name=s.brand.name, niche=s.channel.niche,
                                           audience=s.channel.audience, script_json=script.model_dump_json(indent=1))
        verdict = router.generate(ctx, NAME, system=SYSTEM, prompt=prompt, schema=ReviewVerdict).data
        ok = passes(verdict, cfg.threshold_avg, cfg.threshold_min)
        rounds.append(ReviewRound(round=rnd + 1, verdict=verdict, average=round(verdict.scores.average(), 2), passed=ok))
        ctx.emit("review_score", round=rnd + 1, average=round(verdict.scores.average(), 2), passed=ok)
        if ok or rnd == cfg.max_revisions:
            break
        # revisi oleh penulis
        best_hook = (script.hook_variants[verdict.best_hook_index]
                     if 0 <= verdict.best_hook_index < len(script.hook_variants) else script.hook)
        fix = s.prompt("script_revise").format(
            average=verdict.scores.average(),
            issues="\n".join(f"- {x}" for x in verdict.issues) or "- (tidak disebut)",
            suggestions="\n".join(f"- {x}" for x in verdict.suggestions) or "- (tidak ada)",
            fact_notes=verdict.fact_check_notes or "-", best_hook=best_hook,
            script_json=script.model_dump_json())
        ctx.progress(100 * (rnd + 0.5) / (cfg.max_revisions + 1), "Penulis merevisi naskah")
        revised = router.generate(ctx, script_stage.NAME, system=script_stage.SYSTEM, prompt=fix, schema=Script).data
        problems = script_stage.validate(revised, *s.video.target_words)
        if problems:
            ctx.log.warning("revision_invalid", problems=problems)
        script = script_stage.clean(revised)

    final = rounds[-1]
    script = apply_best_hook(script, final.verdict)
    job.write_model("script.json", script)
    report = ReviewReport(passed=final.passed, rounds=rounds, reviewer=f"{reviewer.provider}/{reviewer.model}",
                          threshold_avg=cfg.threshold_avg, threshold_min=cfg.threshold_min)
    idea = job.read_model("idea.json", Idea) if job.exists("idea.json") else None
    ctx.db.add_hooks(job.id, idea.topic if idea else "", script.hook_variants,
                     final.verdict.best_hook_index, final.verdict.scores.hook_strength)
    if not final.passed and cfg.on_fail == "stop":
        job.write_model("review_failed.json", report)
        raise NonRetryable(f"Naskah tidak lolos review setelah {len(rounds)} putaran "
                           f"(rata-rata {final.average}); lihat review_failed.json")
    job.write_model(OUTPUT, report)
    ctx.emit("artifact", kind="review", preview=f"skor {final.average}")
    return report
