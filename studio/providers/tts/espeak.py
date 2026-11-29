"""TTS offline lewat espeak-ng (+ suara MBROLA Indonesia `mb-id1` jika terpasang).

Kualitas di bawah edge-tts, tetapi berjalan tanpa internet: dipakai sebagai cadangan (`tts.fallback: espeak`)
saat layanan TTS online gagal. Pasang di Ubuntu: `sudo apt install espeak-ng mbrola mbrola-id1`.
Tidak memberi timestamp per kata; pipeline mengestimasi atau memakai whisper.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from ...models import WordTiming

BASE_WPM = 165


def parse_rate(rate: str, base: int = BASE_WPM) -> int:
    """'+8%' -> 178 kata/menit."""
    m = re.fullmatch(r"\s*([+-]?\d+(?:\.\d+)?)%\s*", rate or "")
    pct = float(m.group(1)) if m else 0.0
    return max(80, int(round(base * (1 + pct / 100))))


def mbrola_available(voice: str = "id1") -> bool:
    return any(Path(d, voice).exists() for d in ("/usr/share/mbrola", "/usr/share/mbrola/voices", "/usr/lib/mbrola"))


class EspeakTTS:
    name = "espeak"

    def __init__(self, binary: str | None = None, default_voice: str | None = None):
        self.binary = binary or shutil.which("espeak-ng") or shutil.which("espeak") or "espeak-ng"
        self.default_voice = default_voice or ("mb-id1" if mbrola_available() else "id")

    def synthesize(self, text: str, out_wav: Path, *, voice: str, rate: str) -> list[WordTiming]:
        # nama suara layanan lain (mis. id-ID-ArdiNeural) tidak dikenal espeak -> pakai suara default
        v = voice if voice and (voice.startswith("mb-") or re.fullmatch(r"[a-z]{2,3}(-[a-z]+)?", voice)) else self.default_voice
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        cmd = [self.binary, "-v", v, "-s", str(parse_rate(rate)), "-w", str(out_wav), text]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if r.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size < 100:
            raise RuntimeError(f"espeak-ng gagal ({v}): {r.stderr.strip()[:200]}")
        return []
