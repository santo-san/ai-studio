"""Tahap 1 — Ide: buat & beri skor ide topik, hindari topik yang pernah dibuat."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from ..context import Context
from ..jobs import Job
from ..models import Idea, IdeaBatch
from ..providers.llm import router

NAME = "idea"
OUTPUT = "idea.json"

SYSTEM = ("Kamu riset konten senior untuk channel video pendek edukatif. "
          "Kamu hanya mengusulkan fakta yang benar dan aman untuk semua umur.")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()


def is_duplicate(topic: str, history: list[str], threshold: float = 0.72) -> bool:
    t = _norm(topic)
    tw = set(t.split())
    for h in history:
        n = _norm(h)
        if not n:
            continue
        if SequenceMatcher(None, t, n).ratio() >= threshold:
            return True
        hw = set(n.split())
        if tw and hw and len(tw & hw) / len(tw | hw) >= 0.6:
            return True
    return False


def preferred_category(categories: list[str], counts: dict[str, int]) -> str:
    """Kategori yang paling jarang dipakai belakangan ini (rotasi agar channel bervariasi)."""
    return min(categories, key=lambda c: (counts.get(c, 0), categories.index(c)))


def pick(ideas: list[Idea], history: list[str]) -> Idea | None:
    for idea in sorted(ideas, key=lambda i: i.score, reverse=True):
        if not is_duplicate(idea.topic, history):
            return idea
    return None


def run(ctx: Context, job: Job, topic: str | None = None) -> Idea:
    s = ctx.settings
    history = ctx.db.recent_topics(200)
    if topic:
        idea = Idea(topic=topic, category="manual", angle="", hook_idea="", score=10, reason="Ditentukan manual")
    else:
        pref = preferred_category(s.channel.categories, ctx.db.category_counts())
        prompt = s.prompt("idea").format(
            channel_name=s.brand.name, niche=s.channel.niche, audience=s.channel.audience, count=8,
            categories=", ".join(s.channel.categories), preferred_category=pref,
            history="\n".join(f"- {h}" for h in history[:80]) or "- (belum ada)")
        idea = None
        for attempt in range(2):
            ctx.progress(10 + attempt * 40, "Mencari ide topik")
            batch = router.generate(ctx, NAME, system=SYSTEM, prompt=prompt, schema=IdeaBatch).data
            idea = pick(batch.ideas, history)
            if idea:
                break
            prompt += "\n\nSemua usulan sebelumnya mirip topik lama. Cari topik yang benar-benar berbeda."
        if idea is None:
            raise RuntimeError("Tidak menemukan ide baru yang tidak duplikat")
    job.write_model(OUTPUT, idea)
    ctx.db.add_topic(job.id, idea.topic, idea.category)
    ctx.emit("artifact", kind="idea", preview=idea.topic)
    return idea
