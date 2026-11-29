"""ElevenLabs TTS: suara paling ekspresif (gaya narator YouTube yang heboh), dengan timestamp per karakter.

.env: ELEVENLABS_API_KEY. Pilih suara di elevenlabs.io -> Voices -> Voice Library (filter bahasa Indonesia,
cari "energetic", "narrator", "YouTube"), klik "Add to my voices", salin Voice ID ke `tts.elevenlabs.voice_id`.
Pengaturan ekspresi: stability rendah + style tinggi = lebih bersemangat; speed maks 1.2.
Jangan mengkloning suara orang lain tanpa izin pemilik suaranya (kebijakan ElevenLabs).
"""

from __future__ import annotations

import base64
import re
from pathlib import Path

import httpx

from ...config import secret
from ...models import WordTiming
from ...render import ffmpeg

API = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps"


def speed_from_rate(base: float, rate: str) -> float:
    m = re.fullmatch(r"\s*([+-]?\d+(?:\.\d+)?)%\s*", rate or "")
    pct = float(m.group(1)) if m else 0.0
    return round(min(1.2, max(0.7, base * (1 + pct / 100))), 3)


def words_from_alignment(al: dict) -> list[WordTiming]:
    """Gabungkan timestamp per karakter menjadi timestamp per kata."""
    chars = al.get("characters") or []
    starts = al.get("character_start_times_seconds") or []
    ends = al.get("character_end_times_seconds") or []
    out: list[WordTiming] = []
    buf, t0, t1 = "", 0.0, 0.0
    for ch, s, e in zip(chars, starts, ends):
        if ch.isspace():
            if buf:
                out.append(WordTiming(text=buf, start=round(t0, 3), end=round(t1, 3)))
            buf = ""
            continue
        if not buf:
            t0 = s
        buf += ch
        t1 = e
    if buf:
        out.append(WordTiming(text=buf, start=round(t0, 3), end=round(t1, 3)))
    return out


class ElevenLabsTTS:
    name = "elevenlabs"

    def __init__(self, voice_id: str, model: str = "eleven_multilingual_v2", stability: float = 0.3,
                 similarity_boost: float = 0.8, style: float = 0.6, speed: float = 1.1, language: str = "id",
                 client: httpx.Client | None = None):
        self.voice_id = voice_id
        self.model = model
        self.settings = {"stability": stability, "similarity_boost": similarity_boost, "style": style,
                         "use_speaker_boost": True}
        self.speed = speed
        self.language = language
        self.client = client or httpx.Client(timeout=120)
        self.key = secret("ELEVENLABS_API_KEY")
        self.chars_used = 0

    def synthesize(self, text: str, out_wav: Path, *, voice: str, rate: str) -> list[WordTiming]:
        if not self.key:
            raise RuntimeError("ELEVENLABS_API_KEY belum diisi di .env")
        body = {"text": text, "model_id": self.model, "language_code": self.language,
                "voice_settings": {**self.settings, "speed": speed_from_rate(self.speed, rate)}}
        r = self.client.post(API.format(voice=self.voice_id), params={"output_format": "mp3_44100_128"},
                             json=body, headers={"xi-api-key": self.key})
        if r.status_code != 200:
            try:
                detail = r.json().get("detail")
                detail = detail.get("message", detail) if isinstance(detail, dict) else detail
            except Exception:
                detail = r.text[:200]
            raise RuntimeError(f"ElevenLabs gagal ({r.status_code}): {detail}")
        data = r.json()
        mp3 = out_wav.with_suffix(".mp3")
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        mp3.write_bytes(base64.b64decode(data["audio_base64"]))
        ffmpeg.run(["-i", str(mp3), "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(out_wav)])
        mp3.unlink(missing_ok=True)
        self.chars_used += len(text)
        return words_from_alignment(data.get("alignment") or {})
