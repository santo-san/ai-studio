"""Timestamp per kata dari faster-whisper (opsional) + penyelarasan ke teks naskah.

faster-whisper hanya dipakai jika provider TTS tidak memberi timestamp (mis. ElevenLabs tanpa
alignment). Pasang dengan: uv sync --extra whisper
"""

from __future__ import annotations

from difflib import SequenceMatcher
from pathlib import Path

from ...models import WordTiming
from ...render.subtitles import norm_word

_model_cache: dict[str, object] = {}


def whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False
    return True


def transcribe_words(wav: Path, language: str = "id", model_size: str = "small") -> list[WordTiming]:
    from faster_whisper import WhisperModel

    if model_size not in _model_cache:
        _model_cache[model_size] = WhisperModel(model_size, device="cpu", compute_type="int8")
    model = _model_cache[model_size]
    segments, _ = model.transcribe(str(wav), language=language, word_timestamps=True, vad_filter=False)
    out = []
    for seg in segments:
        for w in seg.words or []:
            out.append(WordTiming(text=w.word.strip(), start=round(w.start, 3), end=round(w.end, 3)))
    return out


def align_words(text: str, recognized: list[WordTiming], total: float) -> list[WordTiming]:
    """Pakai kata dari NASKAH (ejaan benar) dengan waktu dari hasil pengenalan.
    Kata yang tidak cocok diinterpolasi di antara tetangga yang cocok."""
    words = text.split()
    if not words:
        return []
    a = [norm_word(w) for w in words]
    b = [norm_word(w.text) for w in recognized]
    times: list[tuple[float, float] | None] = [None] * len(words)
    for blk in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            r = recognized[blk.b + k]
            times[blk.a + k] = (r.start, r.end)
    # interpolasi celah
    i = 0
    while i < len(words):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(words) and times[j] is None:
            j += 1
        left = times[i - 1][1] if i > 0 else 0.0
        right = times[j][0] if j < len(words) else total
        n = j - i
        step = max(right - left, 0.0) / n
        for k in range(n):
            s = left + step * k
            times[i + k] = (round(s, 3), round(s + step * 0.9, 3))
        i = j
    return [WordTiming(text=w, start=t[0], end=t[1]) for w, t in zip(words, times)]  # type: ignore[index]
