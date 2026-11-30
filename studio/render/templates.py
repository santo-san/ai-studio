"""Template gaya video, dipilih otomatis dari `script.format`."""

from __future__ import annotations

from pathlib import Path

import yaml
from typing import Literal

from pydantic import BaseModel, Field

from ..config import Grade

TEMPLATE_DIR = Path(__file__).parent / "templates"


class GradeOverride(BaseModel):
    saturation: float | None = None
    contrast: float | None = None


class Motion(BaseModel):
    """Motion pack gaya Reels: semua lewat ASS + filter FFmpeg, tanpa dependensi baru.

    captions: karaoke = satu baris, kata aktif membesar (default lama);
              pop     = kata muncul satu per satu sesuai suara, memantul, huruf kapital;
              box     = satu baris, kata aktif diberi kotak warna aksen.
    punch_in: zoom kejut di awal tiap shot (0.08 = 8%), mereda dalam ~0,3 detik.
    whip:     blur geser + kilat singkat di potongan antar-adegan (selaras SFX whoosh).
    progress_bar: bar tipis di tepi atas yang terisi sampai video selesai.
    """

    captions: Literal["karaoke", "pop", "box"] = "karaoke"
    punch_in: float = 0.0
    whip: bool = False
    progress_bar: bool = False


class Template(BaseModel):
    name: str
    description: str = ""
    shot_seconds: float = 3.0
    label: str = ""
    list_badges: bool = False
    grade: GradeOverride = Field(default_factory=GradeOverride)
    sfx_pops: bool = True
    motion: Motion = Field(default_factory=Motion)

    def apply_grade(self, base: Grade) -> Grade:
        g = base.model_copy()
        if self.grade.saturation is not None:
            g.saturation = self.grade.saturation
        if self.grade.contrast is not None:
            g.contrast = self.grade.contrast
        return g


def available() -> list[str]:
    return sorted(p.stem for p in TEMPLATE_DIR.glob("*.yaml"))


def load(name: str) -> Template:
    path = TEMPLATE_DIR / f"{name}.yaml"
    if not path.exists():
        path = TEMPLATE_DIR / "fakta_cepat.yaml"
        name = "fakta_cepat"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Template(name=name, **data)
