"""Tipe bersama untuk uploader platform."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class PublishError(RuntimeError):
    """Upload gagal. `retryable=False` untuk kesalahan konfigurasi/izin yang tidak sembuh dengan diulang."""

    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class PublishResult:
    platform: str
    remote_id: str
    url: str


@dataclass
class Post:
    """Isi yang diunggah: diambil dari outbox job."""
    video: Path
    cover: Path | None
    title: str
    description: str
    tags: list[str]
    caption: str


class Publisher(Protocol):
    name: str

    @property
    def configured(self) -> bool: ...

    def upload(self, post: Post) -> PublishResult: ...

    def views(self, remote_id: str) -> int | None: ...
