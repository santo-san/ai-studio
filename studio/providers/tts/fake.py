"""TTS palsu untuk test/demo offline: nada lembut dengan durasi sesuai jumlah kata."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

from ...models import WordTiming
from .base import estimate_word_timings


class FakeTTS:
    name = "fake"

    def __init__(self, words_per_second: float = 2.6, sample_rate: int = 24000, with_timings: bool = True):
        self.wps = words_per_second
        self.sr = sample_rate
        self.with_timings = with_timings

    def synthesize(self, text: str, out_wav: Path, *, voice: str, rate: str) -> list[WordTiming]:
        n_words = max(len(text.split()), 1)
        dur = n_words / self.wps + 0.2
        frames = int(dur * self.sr)
        with wave.open(str(out_wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.sr)
            data = bytearray()
            for i in range(frames):
                # nada 220 Hz yang naik-turun agar terdengar "berbicara" dan tidak kosong di QC
                amp = 0.25 * (0.6 + 0.4 * math.sin(2 * math.pi * 3 * i / self.sr))
                data += struct.pack("<h", int(32767 * amp * math.sin(2 * math.pi * 220 * i / self.sr)))
            w.writeframes(bytes(data))
        return estimate_word_timings(text, dur) if self.with_timings else []
