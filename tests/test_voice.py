import asyncio
import wave

import pytest

from studio.models import Script, VoiceResult
from studio.providers import factory
from studio.providers.llm.fake import SAMPLE_SCRIPT
from studio.providers.tts.base import estimate_word_timings, wav_duration
from studio.providers.tts.edge import EdgeTTS
from studio.providers.tts.fake import FakeTTS
from studio.stages import voice
from tests.conftest import requires_ffmpeg


def write_script(job, script=SAMPLE_SCRIPT):
    job.write_model("script.json", script)


def test_estimate_word_timings_monotonic():
    w = estimate_word_timings("Halo semua, ini tes. Satu dua tiga!", 3.0)
    assert len(w) == 7
    assert all(a.end <= b.start + 1e-6 for a, b in zip(w, w[1:]))
    assert w[-1].end <= 3.0


def test_voice_stage_offsets_words_per_scene(ctx, job):
    write_script(job)
    res = voice.run(ctx.for_stage(job.id, "voice"), job)
    assert len(res.scenes) == len(SAMPLE_SCRIPT.scenes)
    assert res.scenes[1].start >= res.scenes[0].end + ctx.settings.tts.scene_gap_seconds - 1e-3
    assert abs(wav_duration(job.root / "audio/narration.wav") - res.duration) < 0.01
    for w in res.words:
        sc = res.scenes[w.scene]
        assert sc.start - 1e-3 <= w.start <= sc.end
    assert res.timing_source == "tts"


def test_voice_estimates_when_provider_has_no_timings(ctx, job):
    factory.override("tts", "fake", FakeTTS(with_timings=False))
    write_script(job)
    res = voice.run(ctx.for_stage(job.id, "voice"), job)
    assert res.timing_source == "estimated" and res.words


def test_voice_retries_faster_then_fails_when_too_long(ctx, job):
    rates = []

    class SlowTTS(FakeTTS):
        def synthesize(self, text, out_wav, *, voice, rate):
            rates.append(rate)
            return super().synthesize(text, out_wav, voice=voice, rate=rate)

    factory.override("tts", "fake", SlowTTS(words_per_second=0.8))
    write_script(job)
    with pytest.raises(RuntimeError, match="melebihi batas"):
        voice.run(ctx.for_stage(job.id, "voice"), job)
    assert ctx.settings.tts.rate in rates and ctx.settings.tts.fast_rate in rates


@requires_ffmpeg
def test_edge_tts_word_boundaries(tmp_path, monkeypatch):
    # buat mp3 sungguhan agar konversi ffmpeg ikut teruji
    import subprocess
    mp3 = tmp_path / "src.mp3"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=200:d=1", str(mp3)], check=True)
    audio = mp3.read_bytes()

    class FakeCommunicate:
        def __init__(self, text, voice, rate, boundary):
            assert boundary == "WordBoundary"
            self.text = text

        async def stream(self):
            yield {"type": "WordBoundary", "offset": 1_000_000, "duration": 3_000_000, "text": "Halo"}
            yield {"type": "audio", "data": audio}
            yield {"type": "WordBoundary", "offset": 5_000_000, "duration": 2_000_000, "text": "dunia"}

    out = tmp_path / "out.wav"
    words = EdgeTTS(communicate_cls=FakeCommunicate).synthesize("Halo dunia", out, voice="v", rate="+0%")
    assert [w.text for w in words] == ["Halo", "dunia"]
    assert words[0].start == pytest.approx(0.1) and words[0].end == pytest.approx(0.4)
    with wave.open(str(out)) as w:
        assert w.getnchannels() == 1 and w.getframerate() == 24000
