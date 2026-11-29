"""Gambar AI bergaya claymation orisinal (Imagen atau model gambar Gemini).

- Model `imagen-*`: generate_images dengan aspect ratio 9:16.
- Model lain (mis. `gemini-2.5-flash-image`): generate_content dengan gambar referensi maskot
  (`clay.mascot_reference`) agar maskot lebih konsisten antar video.
Hasil di-cache berdasarkan hash prompt+model sehingga run ulang tidak bayar dua kali.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from ...config import secret
from ...models import Credit
from .base import VisualAsset


class ClayImageError(RuntimeError):
    pass


def build_prompt(style: str, description: str, mascot: str | None) -> str:
    parts = [style.strip(), f"Scene: {description.strip()}"]
    if mascot:
        parts.append(f"Include the channel mascot: {mascot.strip()}")
    parts.append("Original characters only. No text, no letters, no logos, no watermark. Vertical 9:16 framing, "
                 "main subject in the middle third of the frame.")
    return " ".join(parts)


class ClayImageProvider:
    name = "clay"

    def __init__(self, model: str, mascot_reference: Path | None = None, client: Any | None = None):
        self.model = model
        self.mascot_reference = mascot_reference if mascot_reference and mascot_reference.exists() else None
        if client is None:
            from google import genai

            key = secret("GEMINI_API_KEY")
            if not key:
                raise ClayImageError("GEMINI_API_KEY belum diisi di .env (dibutuhkan untuk gambar clay)")
            client = genai.Client(api_key=key)
        self.client = client

    def cache_path(self, prompt: str, cache_dir: Path) -> Path:
        key = hashlib.sha1(f"{self.model}|{prompt}".encode()).hexdigest()[:16]
        return cache_dir / "clay" / f"{key}.png"

    def _imagen(self, prompt: str) -> bytes:
        from google.genai import types

        resp = self.client.models.generate_images(
            model=self.model, prompt=prompt,
            config=types.GenerateImagesConfig(number_of_images=1, aspect_ratio="9:16", output_mime_type="image/png"))
        imgs = getattr(resp, "generated_images", None) or []
        if not imgs or not getattr(imgs[0].image, "image_bytes", None):
            raise ClayImageError("Imagen tidak mengembalikan gambar (mungkin diblokir filter keamanan)")
        return imgs[0].image.image_bytes

    def _gemini(self, prompt: str, with_reference: bool) -> bytes:
        from google.genai import types

        contents: list = [prompt]
        if with_reference and self.mascot_reference:
            contents.append(types.Part.from_bytes(data=self.mascot_reference.read_bytes(), mime_type="image/png"))
            contents[0] = prompt + " Use the attached image as the exact design reference for the mascot."
        resp = self.client.models.generate_content(
            model=self.model, contents=contents,
            config=types.GenerateContentConfig(response_modalities=["IMAGE"],
                                               image_config=types.ImageConfig(aspect_ratio="9:16")))
        for cand in getattr(resp, "candidates", None) or []:
            for part in getattr(cand.content, "parts", None) or []:
                data = getattr(getattr(part, "inline_data", None), "data", None)
                if data:
                    return data
        raise ClayImageError("Model gambar Gemini tidak mengembalikan gambar")

    def generate(self, prompt: str, cache_dir: Path, *, with_mascot_reference: bool = False) -> tuple[VisualAsset, bool]:
        """Kembalikan (aset, dari_cache)."""
        dest = self.cache_path(prompt, cache_dir)
        aid = f"clay:{dest.stem}"
        credit = Credit(source=f"AI ({self.model})", author="AI Studio")
        if dest.exists():
            return VisualAsset(path=dest, kind="image", duration=None, asset_id=aid, credit=credit), True
        dest.parent.mkdir(parents=True, exist_ok=True)
        data = self._imagen(prompt) if self.model.startswith("imagen") else self._gemini(prompt, with_mascot_reference)
        tmp = dest.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(dest)
        return VisualAsset(path=dest, kind="image", duration=None, asset_id=aid, credit=credit), False
