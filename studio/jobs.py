"""Folder per-video: membaca/menulis JSON & aset tiap tahap."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

M = TypeVar("M", bound=BaseModel)


class Job:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.id = self.root.name

    @classmethod
    def create(cls, jobs_dir: Path, now: datetime | None = None) -> "Job":
        now = now or datetime.now()
        base = now.strftime("%Y%m%d-%H%M%S")
        root = jobs_dir / base
        n = 1
        while root.exists():
            n += 1
            root = jobs_dir / f"{base}-{n}"
        root.mkdir(parents=True)
        return cls(root)

    @classmethod
    def open(cls, jobs_dir: Path, job_id: str) -> "Job":
        root = jobs_dir / job_id
        if not root.is_dir():
            raise FileNotFoundError(f"Job tidak ditemukan: {job_id}")
        return cls(root)

    def path(self, rel: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def exists(self, rel: str) -> bool:
        return (self.root / rel).exists()

    def write_model(self, rel: str, model: BaseModel) -> Path:
        p = self.path(rel)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(model.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(p)  # atomic: tahap yang crash tidak meninggalkan JSON setengah jadi
        return p

    def read_model(self, rel: str, cls: type[M]) -> M:
        return cls.model_validate_json((self.root / rel).read_text(encoding="utf-8"))

    def write_json(self, rel: str, data: dict) -> Path:
        p = self.path(rel)
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return p

    def read_json(self, rel: str) -> dict:
        return json.loads((self.root / rel).read_text(encoding="utf-8"))
