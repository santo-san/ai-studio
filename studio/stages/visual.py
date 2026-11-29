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


def clay_scenes(mode: str, n_scenes: int) -> list[int]:
    if mode == "clay":
        return list(range(n_scenes))
    if mode == "hybrid":
        return sorted({0, n_scenes - 1})
    return []


def group_scenes(scenes: list[int], cap: int) -> dict[int, int]:
    """Petakan adegan clay ke indeks gambar (maks `cap` gambar, dibagi rata)."""
    if not scenes or cap <= 0:
        return {}
    n = len(scenes)
    return {sc: min(i * min(cap, n) // n, cap - 1) for i, sc in enumerate(scenes)}


def _clay_assets(ctx: Context, script: Script, scenes: list[int]) -> dict[int, VisualAsset]:
    """Buat gambar clay untuk adegan terpilih; kembalikan {adegan: aset}. Gagal -> adegan dilewati."""
    from ..providers.visual.clay import ClayImageProvider, build_prompt

    s = ctx.settings
    cfg = s.visual.clay
    groups = group_scenes(scenes, cfg.max_images_per_video)
    n_images = len(set(groups.values()))
    spent = ctx.db.spent_this_month("clay")
    if spent + n_images * cfg.usd_per_image > cfg.monthly_budget_usd:
        ctx.log.warning("clay_budget_exhausted", spent_usd=round(spent, 3), cap_usd=round(cfg.monthly_budget_usd, 2))
        ctx.emit("budget_notice", kind="clay", message="Anggaran gambar bulan ini habis, pakai Pexels")
        return {}
    try:
        provider = factory.override_get("visual", "clay") or ClayImageProvider(
            cfg.model, s.path(cfg.mascot_reference) if cfg.mascot_reference else None)
    except Exception as e:
        ctx.log.warning("clay_unavailable", error=str(e))
        return {}
    by_image: dict[int, VisualAsset] = {}
    out: dict[int, VisualAsset] = {}
    last = len(script.scenes) - 1
    for sc in scenes:
        img = groups[sc]
        if img not in by_image:
            scene = script.scenes[sc]
            with_mascot = sc in (0, last)
            prompt = build_prompt(s.brand.clay_style.style_prompt, scene.visual_description,
                                  s.brand.clay_style.mascot if with_mascot else None)
            ctx.progress(100 * sc / len(script.scenes), f"Membuat gambar clay adegan {sc + 1}")
            try:
                asset, cached = provider.generate(prompt, s.cache_dir, with_mascot_reference=with_mascot)
            except Exception as e:
                ctx.log.warning("clay_generate_failed", scene=sc, error=str(e))
                continue
            if not cached:
                ctx.record_cost(provider="clay", model=cfg.model, units=1, usd=cfg.usd_per_image)
            by_image[img] = asset
        if img in by_image:
            out[sc] = by_image[img]
    return out


def run(ctx: Context, job: Job) -> VisualPlan:
    s = ctx.settings
    script = job.read_model("script.json", Script)
    voice = job.read_model("audio/voice.json", VoiceResult)
    total = round(voice.duration + s.video.outro_seconds, 3)
    shot_seconds = templates.load(script.format).shot_seconds or s.visual.shot_seconds
    slots = plan_slots(voice, total, shot_seconds, s.video.fps)

    clay = _clay_assets(ctx, script, clay_scenes(s.visual.mode, len(script.scenes)))
    stock_needed = any(i not in clay for i in range(len(script.scenes)))

    primary = None
    if stock_needed:
        try:
            primary = factory.visual(s.visual.provider, s)
        except Exception as e:  # mis. API key belum diisi
            if not s.visual.fallback_provider:
                raise
            ctx.log.warning("visual_provider_unavailable", provider=s.visual.provider, error=str(e))
    fallback = None

    used: set[str] = set()
    shots: list[Shot] = []
    for scene_idx, scene in enumerate(script.scenes):
        scene_slots = [sl for sl in slots if sl[0] == scene_idx]
        if not scene_slots:
            continue
        need = len(scene_slots)
        longest = max(d for _, _, d in scene_slots)
        assets: list[VisualAsset] = []
        if scene_idx in clay:
            assets = [clay[scene_idx]]
        elif primary is not None:
            ctx.progress(100 * scene_idx / len(script.scenes), f"Mencari visual: {scene.visual_query}")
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
    ctx.emit("artifact", kind="visual", preview=f"{len(shots)} shot, {len(clay)} adegan clay")
    return plan
