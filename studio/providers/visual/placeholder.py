"""Visual cadangan tanpa internet: gradien bergerak dengan warna brand (dibuat ffmpeg)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from ...models import Credit
from ...render import ffmpeg
from .base import VisualAsset

PALETTES = [("0x1E2A78", "0x3B5BDB"), ("0x0B0F2E", "0x1E2A78"), ("0x3B5BDB", "0x7048E8"),
            ("0x1E2A78", "0x0CA678"), ("0x5F3DC4", "0x1E2A78")]


class PlaceholderProvider:
    name = "placeholder"

    def __init__(self, width: int = 1080, height: int = 1920):
        self.w, self.h = width, height

    def fetch(self, query: str, *, count: int, min_duration: float, exclude: set[str],
              cache_dir: Path) -> list[VisualAsset]:
        cache = cache_dir / "placeholder"
        cache.mkdir(parents=True, exist_ok=True)
        out = []
        i = 0
        while len(out) < count:
            key = hashlib.sha1(f"{query}:{i}:{self.w}x{self.h}".encode()).hexdigest()[:10]
            i += 1
            aid = f"placeholder:{key}"
            if aid in exclude:
                continue
            c0, c1 = PALETTES[int(key, 16) % len(PALETTES)]
            dur = max(min_duration, 4.0)
            dest = cache / f"{key}.mp4"
            if not dest.exists():
                ffmpeg.run(["-f", "lavfi", "-i",
                            f"gradients=s={self.w}x{self.h}:c0={c0}:c1={c1}:speed=0.03:duration={dur:.2f}:rate=30",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(dest)])
            out.append(VisualAsset(path=dest, kind="video", duration=dur, asset_id=aid,
                                   credit=Credit(source="placeholder")))
        return out
