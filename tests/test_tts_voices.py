"""Suara ekspresif: ElevenLabs (HTTP di-mock respx) dan Gemini TTS (client palsu), rantai fallback TTS."""

import base64
import json
import wave
from types import SimpleNamespace

import pytest
import respx

from studio.providers import factory
from studio.providers.llm.fake import SAMPLE_SCRIPT
from studio.providers.tts import elevenlabs as el
from studio.providers.tts.gemini_tts import GeminiTTS


def _fake_ffmpeg(args):
    out = args[-1]
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\0\0" * 24000)


def test_words_from_alignment_and_speed():
    text = "Halo semua, gurita!"
    al = {"characters": list(text),
          "character_start_times_seconds": [i * 0.1 for i in range(len(text))],
          "character_end_times_seconds": [i * 0.1 + 0.08 for i in range(len(text))]}
    words = el.words_from_alignment(al)
    assert [w.text for w in words] == ["Halo", "semua,", "gurita!"]
    assert words[1].start == 0.5 and words[1].end == pytest.approx(1.08)
    assert el.speed_from_rate(1.1, "+8%") == 1.188 and el.speed_from_rate(1.1, "+30%") == 1.2
    assert el.speed_from_rate(1.0, "-50%") == 0.7


@respx.mock
def test_elevenlabs_synthesize(monkeypatch, tmp_path):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "xi-secret")
    monkeypatch.setattr(el.ffmpeg, "run", _fake_ffmpeg)
    text = "Tahukah kamu"
    route = respx.post("https://api.elevenlabs.io/v1/text-to-speech/VOICE1/with-timestamps").respond(200, json={
        "audio_base64": base64.b64encode(b"ID3fake").decode(),
        "alignment": {"characters": list(text), "character_start_times_seconds": [i * 0.05 for i in range(12)],
                      "character_end_times_seconds": [i * 0.05 + 0.04 for i in range(12)]}})
    tts = el.ElevenLabsTTS("VOICE1", style=0.7, speed=1.1)
    words = tts.synthesize(text, tmp_path / "a.wav", voice="ignored", rate="+0%")
    assert [w.text for w in words] == ["Tahukah", "kamu"] and (tmp_path / "a.wav").exists()
    req = route.calls[0].request
    body = json.loads(req.content)
    assert req.headers["xi-api-key"] == "xi-secret" and body["language_code"] == "id"
    assert body["voice_settings"]["style"] == 0.7 and body["voice_settings"]["speed"] == 1.1
    assert tts.chars_used == len(text)


@respx.mock
def test_elevenlabs_errors(monkeypatch, tmp_path):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ELEVENLABS_API_KEY"):
        el.ElevenLabsTTS("V").synthesize("x", tmp_path / "a.wav", voice="", rate="")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    respx.post("https://api.elevenlabs.io/v1/text-to-speech/V/with-timestamps").respond(
        401, json={"detail": {"status": "quota_exceeded", "message": "kuota habis"}})
    with pytest.raises(RuntimeError, match="kuota habis"):
        el.ElevenLabsTTS("V").synthesize("x", tmp_path / "a.wav", voice="", rate="")


def test_gemini_tts_writes_wav_with_style(tmp_path):
    calls = []

    class Models:
        def generate_content(self, model, contents, config):
            calls.append((model, contents, config))
            part = SimpleNamespace(inline_data=SimpleNamespace(data=b"\1\0" * 4800))
            return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])

    tts = GeminiTTS(voice="Fenrir", client=SimpleNamespace(models=Models()))
    assert tts.synthesize("Gurita punya tiga jantung", tmp_path / "g.wav", voice="", rate="") == []
    with wave.open(str(tmp_path / "g.wav")) as w:
        assert w.getframerate() == 24000 and w.getnframes() == 4800
    model, contents, cfg = calls[0]
    assert "heboh" in contents and contents.endswith("Gurita punya tiga jantung")
    assert cfg.speech_config.voice_config.prebuilt_voice_config.voice_name == "Fenrir"


def test_factory_builds_from_config(settings):
    settings.tts.elevenlabs.voice_id = "ABC"
    settings.tts.gemini.voice = "Fenrir"
    e = factory.tts("elevenlabs", settings)
    g = factory.tts("gemini", settings)
    assert e.voice_id == "ABC" and e.settings["stability"] == settings.tts.elevenlabs.stability
    assert g.voice == "Fenrir" and "heboh" in g.style


def test_tts_chain_and_cost(ctx, job):
    from studio.providers.tts.fake import FakeTTS
    from studio.stages import voice

    class Broken:
        def synthesize(self, *a, **k):
            raise RuntimeError("down")

    ctx.settings.tts.provider = "elevenlabs"
    ctx.settings.tts.fallback = ["gemini", "edge"]
    assert ctx.settings.tts.chain() == ["elevenlabs", "gemini", "edge"]
    factory.override("tts", "elevenlabs", Broken())
    factory.override("tts", "gemini", FakeTTS())
    res = voice.synthesize(ctx.for_stage(job.id, "voice"), job, SAMPLE_SCRIPT, "+0%")
    assert res.provider == "gemini"
    with ctx.db.conn() as c:
        row = c.execute("SELECT provider, units, usd FROM costs WHERE provider='gemini'").fetchone()
    chars = sum(len(s.narration) for s in SAMPLE_SCRIPT.scenes)
    assert row["units"] == chars and row["usd"] == pytest.approx(chars / 1000 * 0.01)
