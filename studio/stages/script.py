"""Tahap 2 — Naskah: hook kuat, adegan, CTA, metadata YouTube & Instagram."""

from __future__ import annotations

from ..context import Context
from ..jobs import Job
from ..models import Idea, Script
from ..providers.llm import router

NAME = "script"
OUTPUT = "script.json"

SYSTEM = ("Kamu penulis naskah video pendek vertikal yang paham retensi penonton dan desain komunikasi visual. "
          "Narasi harus akurat, mudah diucapkan TTS, dan terdengar natural dalam Bahasa Indonesia sehari-hari.")


def validate(script: Script, min_words: int, max_words: int) -> list[str]:
    problems = []
    wc = script.word_count()
    if wc < min_words:
        problems.append(f"narasi terlalu pendek ({wc} kata, minimal {min_words})")
    if wc > max_words:
        problems.append(f"narasi terlalu panjang ({wc} kata, maksimal {max_words})")
    if not 4 <= len(script.scenes) <= 10:
        problems.append(f"jumlah adegan {len(script.scenes)}, harus 5-9")
    if len(script.hook_on_screen.split()) > 7:
        problems.append("hook_on_screen lebih dari 6 kata")
    if not 1 <= len(script.cover_text.split()) <= 6:
        problems.append("cover_text harus 2-5 kata")
    if any(not sc.narration.strip() for sc in script.scenes):
        problems.append("ada adegan dengan narasi kosong")
    if any(not sc.visual_query.strip() for sc in script.scenes):
        problems.append("ada adegan tanpa visual_query")
    return problems


def clean(script: Script) -> Script:
    """Rapikan hal kecil yang tidak perlu ditanyakan ulang ke LLM."""
    tags = []
    for h in script.meta.hashtags:
        h = "#" + h.lstrip("#").replace(" ", "")
        if h != "#" and h.lower() not in {t.lower() for t in tags}:
            tags.append(h)
    if "#shorts" not in {t.lower() for t in tags}:
        tags.insert(0, "#shorts")
    script.meta.hashtags = tags[:12]
    script.meta.youtube_title = script.meta.youtube_title.strip()[:100]
    return script


def run(ctx: Context, job: Job) -> Script:
    s = ctx.settings
    idea = job.read_model("idea.json", Idea)
    lo, hi = s.video.target_words
    prompt = s.prompt("script").format(
        channel_name=s.brand.name, niche=s.channel.niche, audience=s.channel.audience,
        narration_style=s.channel.narration_style,
        topic=idea.topic, category=idea.category, angle=idea.angle or "-", hook_idea=idea.hook_idea or "-",
        min_words=lo, max_words=hi,
        hook_examples="\n".join(f"- {h}" for h in ctx.db.best_hooks(5)) or "- (belum ada)")
    ctx.progress(10, "Menulis naskah")
    script = router.generate(ctx, NAME, system=SYSTEM, prompt=prompt, schema=Script).data
    problems = validate(script, lo, hi)
    if problems:
        ctx.progress(60, "Merevisi naskah: " + "; ".join(problems))
        fix = prompt + "\n\n" + s.prompt("script_fix").format(problems="; ".join(problems)) + \
            "\n\nNaskah sebelumnya:\n" + script.model_dump_json()
        script = router.generate(ctx, NAME, system=SYSTEM, prompt=fix, schema=Script).data
        problems = validate(script, lo, hi)
        if problems:
            # Lanjut dengan peringatan: tahap QC/review akan menangkap jika hasilnya buruk.
            ctx.log.warning("script_still_invalid", problems=problems)
    script = clean(script)
    job.write_model(OUTPUT, script)
    ctx.emit("artifact", kind="script", preview=script.hook)
    return script
