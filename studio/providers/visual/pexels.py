"""Stok video Pexels (gratis, lisensi bebas pakai). Dokumentasi: https://www.pexels.com/api/documentation/"""

from __future__ import annotations

from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from ...config import secret
from ...models import Credit
from .base import VisualAsset

API = "https://api.pexels.com/videos/search"


class PexelsError(RuntimeError):
    pass


def choose_file(video_files: list[dict], target_h: int = 1920) -> dict | None:
    """Pilih file mp4 potret terkecil yang tingginya >= target; jika tidak ada, yang tertinggi."""
    mp4 = [f for f in video_files if f.get("file_type") == "video/mp4" and f.get("width") and f.get("height")]
    portrait = [f for f in mp4 if f["height"] >= f["width"]] or mp4
    if not portrait:
        return None
    big_enough = sorted((f for f in portrait if f["height"] >= target_h), key=lambda f: f["height"])
    return big_enough[0] if big_enough else max(portrait, key=lambda f: f["height"])


class PexelsProvider:
    name = "pexels"

    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None, target_h: int = 1920):
        self.api_key = api_key or secret("PEXELS_API_KEY")
        if not self.api_key:
            raise PexelsError("PEXELS_API_KEY belum diisi di .env")
        self.client = client or httpx.Client(timeout=60, follow_redirects=True)
        self.target_h = target_h

    @retry(retry=retry_if_exception_type(httpx.TransportError), stop=stop_after_attempt(3),
           wait=wait_exponential(min=1, max=10), reraise=True)
    def _search(self, query: str, per_page: int = 20) -> list[dict]:
        r = self.client.get(API, params={"query": query, "orientation": "portrait", "per_page": per_page},
                            headers={"Authorization": self.api_key})
        if r.status_code == 429:
            raise PexelsError("Pexels rate limit tercapai")
        r.raise_for_status()
        return r.json().get("videos", [])

    @retry(retry=retry_if_exception_type(httpx.TransportError), stop=stop_after_attempt(3),
           wait=wait_exponential(min=1, max=10), reraise=True)
    def _download(self, url: str, dest: Path) -> None:
        tmp = dest.with_suffix(".part")
        with self.client.stream("GET", url) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    f.write(chunk)
        tmp.replace(dest)

    def fetch(self, query: str, *, count: int, min_duration: float, exclude: set[str],
              cache_dir: Path) -> list[VisualAsset]:
        cache = cache_dir / "pexels"
        cache.mkdir(parents=True, exist_ok=True)
        videos = self._search(query)
        # yang durasinya cukup didahulukan; sisanya tetap boleh (akan di-loop)
        videos.sort(key=lambda v: (v.get("duration", 0) < min_duration,))
        out: list[VisualAsset] = []
        for v in videos:
            vid = f"pexels:{v['id']}"
            if vid in exclude:
                continue
            f = choose_file(v.get("video_files", []), self.target_h)
            if not f:
                continue
            dest = cache / f"{v['id']}_{f['id']}.mp4"
            if not dest.exists():
                self._download(f["link"], dest)
            user = v.get("user") or {}
            out.append(VisualAsset(path=dest, kind="video", duration=float(v.get("duration") or 0),
                                   asset_id=vid,
                                   credit=Credit(author=user.get("name", ""), url=v.get("url", ""), source="Pexels")))
            if len(out) >= count:
                break
        return out
