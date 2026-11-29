"""Membuat provider TTS/visual dari nama di config. Test bisa menyuntik instance lewat `override`."""

from __future__ import annotations

from typing import Any

from ..config import Settings

_overrides: dict[tuple[str, str], Any] = {}


def override(kind: str, name: str, instance: Any) -> None:
    _overrides[(kind, name)] = instance


def override_get(kind: str, name: str):
    return _overrides.get((kind, name))


def reset() -> None:
    _overrides.clear()


def tts(name: str, settings: Settings | None = None):
    if ("tts", name) in _overrides:
        return _overrides[("tts", name)]
    if name == "elevenlabs":
        from .tts.elevenlabs import ElevenLabsTTS
        c = settings.tts.elevenlabs if settings else None
        if c is None:
            from ..config import ElevenLabsCfg
            c = ElevenLabsCfg()
        return ElevenLabsTTS(c.voice_id, c.model, c.stability, c.similarity_boost, c.style, c.speed,
                             settings.channel.language if settings else "id")
    if name == "gemini":
        from ..config import GeminiTTSCfg
        from .tts.gemini_tts import DEFAULT_STYLE, GeminiTTS
        g = settings.tts.gemini if settings else GeminiTTSCfg()
        return GeminiTTS(g.model, g.voice, g.style or DEFAULT_STYLE)
    if name == "edge":
        from .tts.edge import EdgeTTS
        return EdgeTTS()
    if name == "fake":
        from .tts.fake import FakeTTS
        return FakeTTS()
    if name == "espeak":
        from .tts.espeak import EspeakTTS
        return EspeakTTS()
    raise ValueError(f"Provider TTS tidak dikenal: {name}")


def visual(name: str, settings: Settings):
    if ("visual", name) in _overrides:
        return _overrides[("visual", name)]
    if name == "pexels":
        from .visual.pexels import PexelsProvider
        return PexelsProvider(target_h=settings.video.height)
    if name == "placeholder":
        from .visual.placeholder import PlaceholderProvider
        return PlaceholderProvider(settings.video.width, settings.video.height)
    raise ValueError(f"Provider visual tidak dikenal: {name}")
