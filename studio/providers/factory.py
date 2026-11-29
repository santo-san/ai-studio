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


def tts(name: str):
    if ("tts", name) in _overrides:
        return _overrides[("tts", name)]
    if name == "edge":
        from .tts.edge import EdgeTTS
        return EdgeTTS()
    if name == "fake":
        from .tts.fake import FakeTTS
        return FakeTTS()
    if name == "espeak":
        from .tts.espeak import EspeakTTS
        return EspeakTTS()
    raise ValueError(f"Provider TTS tidak dikenal: {name} (ElevenLabs/Gemini TTS menyusul)")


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
