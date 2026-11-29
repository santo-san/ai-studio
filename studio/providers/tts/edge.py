"""edge-tts: TTS gratis dari Microsoft Edge, memberi word boundary (timestamp per kata)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from ...models import WordTiming
from ...render import ffmpeg

TICKS_PER_SECOND = 10_000_000  # offset edge-tts dalam satuan 100 ns


class EdgeTTS:
    name = "edge"

    def __init__(self, communicate_cls=None):
        if communicate_cls is None:
            import edge_tts
            communicate_cls = edge_tts.Communicate
        self._communicate = communicate_cls

    async def _stream(self, text: str, voice: str, rate: str, mp3_path: Path) -> list[WordTiming]:
        comm = self._communicate(text, voice, rate=rate, boundary="WordBoundary")
        words: list[WordTiming] = []
        with open(mp3_path, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start = chunk["offset"] / TICKS_PER_SECOND
                    end = (chunk["offset"] + chunk["duration"]) / TICKS_PER_SECOND
                    words.append(WordTiming(text=chunk["text"], start=round(start, 3), end=round(end, 3)))
        return words

    def synthesize(self, text: str, out_wav: Path, *, voice: str, rate: str) -> list[WordTiming]:
        mp3 = out_wav.with_suffix(".mp3")
        words = asyncio.run(self._stream(text, voice, rate, mp3))
        if not mp3.exists() or mp3.stat().st_size == 0:
            raise RuntimeError("edge-tts tidak mengembalikan audio")
        ffmpeg.run(["-i", str(mp3), "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(out_wav)])
        mp3.unlink(missing_ok=True)
        return words
