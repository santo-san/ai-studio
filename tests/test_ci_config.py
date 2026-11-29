"""Config untuk workflow GitHub Actions "Buat video contoh"."""

import importlib.util

from studio.config import ROOT, load_settings

spec = importlib.util.spec_from_file_location("ci_config", ROOT / "scripts" / "ci_config.py")
ci_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_config)


def test_ci_config_with_all_keys(monkeypatch, tmp_path):
    for k, v in {"TTS_PROVIDER": "elevenlabs", "VOICE_ID": "RIRI", "VISUAL_MODE": "hybrid",
                 "PEXELS_API_KEY": "p", "GEMINI_API_KEY": "g"}.items():
        monkeypatch.setenv(k, v)
    s = load_settings(ci_config.main(tmp_path / "c.yaml"))
    assert s.tts.chain() == ["elevenlabs", "edge", "espeak"] and s.tts.elevenlabs.voice_id == "RIRI"
    assert s.visual.mode == "hybrid" and s.visual.provider == "pexels"
    assert not s.publish.enabled and s.publish.mode == "draft"
    assert all(not f.provider.endswith("_cli") for t in s.llm.tasks.values() for f in t.fallback)


def test_ci_config_minimal_keys(monkeypatch, tmp_path):
    for k in ("TTS_PROVIDER", "VOICE_ID", "VISUAL_MODE", "PEXELS_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    s = load_settings(ci_config.main(tmp_path / "c.yaml"))
    assert s.tts.provider == "edge" and s.visual.provider == "placeholder" and s.visual.mode == "pexels"
    assert {t.provider for t in s.llm.tasks.values()} == {"anthropic"}
