"""Tahap 4 — Suara: narasi per adegan via TTSProvider, digabung jadi satu WAV + timestamp kata."""

from __future__ import annotations

import wave
from pathlib import Path

from ..context import Context
from ..errors import NonRetryable
from ..jobs import Job
from ..models import SceneTiming, Script, VoiceResult, WordTiming
from ..providers import factory
from ..providers.tts import align
from ..providers.tts.base import estimate_word_timings, wav_duration

NAME = "voice"
OUTPUT = "audio/voice.json"


def concat_wavs(parts: list[Path], out: Path, gap: float) -> list[tuple[float, float]]:
    """Gabungkan WAV mono dengan jeda hening; kembalikan (start, end) tiap bagian."""
    spans = []
    with wave.open(str(parts[0]), "rb") as first:
        params = first.getparams()
    sr, width, ch = params.framerate, params.sampwidth, params.nchannels
    silence = b"\x00" * int(gap * sr) * width * ch
    t = 0.0
    with wave.open(str(out), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(width)
        w.setframerate(sr)
        for i, p in enumerate(parts):
            with wave.open(str(p), "rb") as r:
                if (r.getframerate(), r.getsampwidth(), r.getnchannels()) != (sr, width, ch):
                    raise ValueError(f"Format WAV berbeda: {p}")
                frames = r.readframes(r.getnframes())
                dur = r.getnframes() / sr
            w.writeframes(frames)
            spans.append((round(t, 3), round(t + dur, 3)))
            t += dur
            if i < len(parts) - 1:
                w.writeframes(silence)
                t += gap
    return spans


def synthesize(ctx: Context, job: Job, script: Script, rate: str) -> VoiceResult:
    chain = ctx.settings.tts.chain()
    for i, provider in enumerate(chain):
        try:
            return _synthesize(ctx, job, script, rate, provider)
        except Exception as e:
            if i == len(chain) - 1:
                raise
            # semua adegan diulang dengan provider cadangan agar format & suara seragam
            ctx.log.warning("tts_fallback", provider=provider, fallback=chain[i + 1], error=str(e))
    raise RuntimeError("tidak ada provider TTS")


def _synthesize(ctx: Context, job: Job, script: Script, rate: str, provider: str) -> VoiceResult:
    s = ctx.settings
    tts = factory.tts(provider, s)
    chars = 0
    parts: list[Path] = []
    per_scene_words: list[list[WordTiming]] = []
    source = "tts"
    for i, scene in enumerate(script.scenes):
        ctx.progress(100 * i / len(script.scenes), f"Merekam adegan {i + 1}/{len(script.scenes)}")
        wav = job.path(f"audio/parts/scene_{i:02d}.wav")
        words = tts.synthesize(scene.narration, wav, voice=s.tts.voice, rate=rate)
        chars += len(scene.narration)
        if not words:
            dur = wav_duration(wav)
            if s.tts.whisper and align.whisper_available():
                recognized = align.transcribe_words(wav, s.channel.language, s.tts.whisper_model)
                words = align.align_words(scene.narration, recognized, dur)
                source = "whisper"
            else:
                words = estimate_word_timings(scene.narration, dur)
                source = "estimated"
        parts.append(wav)
        per_scene_words.append(words)

    paid = getattr(s.tts, provider, None)
    if paid is not None and hasattr(paid, "usd_per_1k_chars"):
        ctx.record_cost(provider=provider, model=getattr(paid, "model", provider), units=chars,
                        usd=chars / 1000 * paid.usd_per_1k_chars)
    spans = concat_wavs(parts, job.path("audio/narration.wav"), s.tts.scene_gap_seconds)
    all_words: list[WordTiming] = []
    scenes: list[SceneTiming] = []
    for i, ((start, end), words) in enumerate(zip(spans, per_scene_words)):
        scenes.append(SceneTiming(index=i, start=start, end=end))
        for w in words:
            all_words.append(WordTiming(text=w.text, start=round(start + w.start, 3),
                                        end=round(min(start + w.end, end), 3), scene=i))
    return VoiceResult(provider=provider, voice=s.tts.voice, rate=rate, duration=spans[-1][1],
                       scenes=scenes, words=all_words, timing_source=source)


def run(ctx: Context, job: Job) -> VoiceResult:
    s = ctx.settings
    script = job.read_model("script.json", Script)
    limit = s.video.max_seconds - s.video.outro_seconds
    result = synthesize(ctx, job, script, s.tts.rate)
    if result.duration > limit and s.tts.fast_rate != s.tts.rate:
        ctx.log.warning("narration_too_long", duration=result.duration, limit=limit, retry_rate=s.tts.fast_rate)
        result = synthesize(ctx, job, script, s.tts.fast_rate)
    if result.duration > limit:
        raise NonRetryable(f"Narasi {result.duration:.1f} dtk melebihi batas {limit:.1f} dtk; perpendek naskah")
    job.write_model(OUTPUT, result)
    ctx.emit("artifact", kind="audio", preview=f"{result.duration:.1f} dtk")
    return result
