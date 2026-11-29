"""Interface VisualProvider: cari & unduh aset visual untuk satu adegan."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from ...models import Credit


@dataclass
class VisualAsset:
    path: Path
    kind: Literal["video", "image"]
    duration: float | None  # None untuk gambar
    asset_id: str
    credit: Credit = field(default_factory=Credit)


class VisualProvider(Protocol):
    name: str

    def fetch(self, query: str, *, count: int, min_duration: float, exclude: set[str],
              cache_dir: Path) -> list[VisualAsset]:
        """Kembalikan hingga `count` aset berbeda (id tidak ada di `exclude`)."""
        ...
