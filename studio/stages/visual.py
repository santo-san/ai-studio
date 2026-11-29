"""Tahap 6 — Visual: tiap adegan dipecah jadi shot 2-4 dtk, aset dicari lewat VisualProvider."""

from __future__ import annotations

from ..context import Context
from ..jobs import Job
from ..models import Script, Shot, VisualPlan, VoiceResult
from ..providers import factory
from ..providers.visual.base import VisualAsset
from ..render import templates

NAME = "visual"
OUTPUT = "visuals/plan.json"


def plan_slots(voice: VoiceResult, total: float, shot_seconds: float, fps: int) -> list[tuple[int, float, float]]:
    """Kembalikan (scene, start, duration) untuk setiap shot; batas shot dibulatkan ke frame."""
    bounds = [0.0] + [sc.start for sc in voice.scenes[1:]] + [total]
    slots = []
    for i in range(len(voice.scenes)):
        a, b = bounds[i], bounds[i + 1]
        n = max(1, round((b - a) / shot_seconds))
        for j in range(n):
            s = round((a + (b - a) * j / n) * fps) / fps
            e = round((a + (b - a) * (j + 1) / n) * fps) / fps
            if e > s:
                slots.append((i, round(s, 4), round(e - s, 4)))
    return slots


def _fallback_queries(query: str) -> list[str]:
    words = query.split()
    out = []
    if len(words) > 2:
        out.append(" ".join(words[:2]))
    if len(words) > 1:
        out.append(words[0])
    return out


def run(ctx: Context, job: Job) -> VisualPlan:
    s = ctx.settings
    script = job.read_model("script.json", Script)
    voice = job.read_model("audio/voice.json", VoiceResult)
    total = round(voice.duration + s.video.outro_seconds, 3)
    shot_seconds = templates.load(script.format).shot_seconds or s.visual.shot_seconds
    slots = plan_slots(voice, total, shot_seconds, s.video.fps)

    try:
        primary = factory.visual(s.visual.provider, s)
    except Exception as e:  # mis. API key belum diisi
        if not s.visual.fallback_provider:
            raise
        ctx.log.warning("visual_provider_unavailable", provider=s.visual.provider, error=str(e))
        primary = None
    fallback = None

    used: set[str] = set()
    shots: list[Shot] = []
    for scene_idx, scene in enumerate(script.scenes):
        scene_slots = [sl for sl in slots if sl[0] == scene_idx]
        if not scene_slots:
            continue
        ctx.progress(100 * scene_idx / len(script.scenes), f"Mencari visual: {scene.visual_query}")
        need = len(scene_slots)
        longest = max(d for _, _, d in scene_slots)
        assets: list[VisualAsset] = []
        if primary is not None:
            for q in [scene.visual_query, *_fallback_queries(scene.visual_query)]:
                try:
                    assets += primary.fetch(q, count=need - len(assets), min_duration=longest,
                                            exclude=used | {a.asset_id for a in assets}, cache_dir=s.cache_dir)
                except Exception as e:
                    ctx.log.warning("visual_fetch_failed", provider=primary.name, query=q, error=str(e))
                if len(assets) >= need:
                    break
        if not assets:
            if fallback is None and s.visual.fallback_provider:
                fallback = factory.visual(s.visual.fallback_provider, s)
            if fallback is None:
                raise RuntimeError(f"Tidak ada visual untuk '{scene.visual_query}'")
            assets = fallback.fetch(scene.visual_query, count=need, min_duration=longest,
                                    exclude=used, cache_dir=s.cache_dir)
        for k, (_, start, dur) in enumerate(scene_slots):
            a = assets[k % len(assets)]
            reuse = k // len(assets)
            offset = 0.0
            if a.kind == "video" and a.duration:
                spare = max(a.duration - dur, 0.0)
                offset = min(spare, 0.8 + reuse * (dur + 0.5)) if spare > 0 else 0.0
            used.add(a.asset_id)
            shots.append(Shot(index=len(shots), scene=scene_idx, start=start, duration=dur, kind=a.kind,
                              path=str(a.path), source_offset=round(offset, 2), query=scene.visual_query,
                              credit=a.credit))
    plan = VisualPlan(total_duration=total, shots=shots)
    job.write_model(OUTPUT, plan)
    ctx.emit("artifact", kind="visual", preview=f"{len(shots)} shot")
    return plan
