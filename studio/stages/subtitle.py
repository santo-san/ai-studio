"""Tahap 5 — Subtitle: ASS karaoke per kata dari timestamp TTS (fallback estimasi)."""

from __future__ import annotations

from ..context import Context
from ..jobs import Job
from ..models import Script, VoiceResult
from ..render import templates
from ..render.subtitles import build_video_ass

NAME = "subtitle"
OUTPUT = "subs/subtitles.ass"


def has_logo(ctx: Context) -> bool:
    logo = ctx.settings.brand.watermark.logo
    return bool(logo) and ctx.settings.path(logo).exists()


def run(ctx: Context, job: Job) -> str:
    s = ctx.settings
    script = job.read_model("script.json", Script)
    voice = job.read_model("audio/voice.json", VoiceResult)
    total = round(voice.duration + s.video.outro_seconds, 3)
    tpl = templates.load(script.format)
    ass = build_video_ass(voice, script, s.brand, s.video.width, s.video.height, total,
                          with_text_watermark=not has_logo(ctx), label=tpl.label, list_badges=tpl.list_badges,
                          motion=tpl.motion)
    job.path(OUTPUT).write_text(ass, encoding="utf-8")
    ctx.emit("artifact", kind="subtitle", preview=f"{len(voice.words)} kata")
    return OUTPUT
