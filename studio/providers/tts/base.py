"""Interface TTSProvider: tulis WAV dan kembalikan timestamp per kata (jika tersedia)."""

from __future__ import annotations

import re
import wave
from pathlib import Path
from typing import Protocol

from ...models import WordTiming


class TTSProvider(Protocol):
    name: str

    def synthesize(self, text: str, out_wav: Path, *, voice: str, rate: str) -> list[WordTiming]:
        """Tulis audio mono WAV ke out_wav. Kembalikan timestamp kata relatif terhadap awal file
        (list kosong jika provider tidak menyediakan; pipeline akan mengestimasi)."""
        ...


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


_WORD = re.compile(r"\S+")


def estimate_word_timings(text: str, total: float, lead: float = 0.05) -> list[WordTiming]:
    """Fallback: bagi durasi proporsional dengan panjang kata (+ jeda setelah tanda baca)."""
    words = _WORD.findall(text)
    if not words:
        return []
    weights = [len(w) + (3 if w[-1] in ".,!?;:" else 0) + 1 for w in words]
    usable = max(total - lead * 2, 0.1)
    scale = usable / sum(weights)
    t = lead
    out = []
    for w, wt in zip(words, weights):
        dur = wt * scale
        out.append(WordTiming(text=w, start=round(t, 3), end=round(t + dur * 0.9, 3)))
        t += dur
    return out
