"""Pembungkus tipis untuk ffmpeg/ffprobe."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path


class FFmpegError(RuntimeError):
    pass


def require() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise FFmpegError(f"{tool} tidak ditemukan. Pasang dengan: sudo apt install ffmpeg")


def run(args: list[str], cwd: Path | None = None, timeout: int = 1800) -> str:
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error", *args]
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise FFmpegError(f"ffmpeg gagal ({proc.returncode}): {proc.stderr.strip()[-2000:]}")
    return proc.stderr


def run_capture_stderr(args: list[str], cwd: Path | None = None, timeout: int = 600) -> str:
    """Jalankan ffmpeg dengan loglevel info (untuk filter analisis seperti volumedetect)."""
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", *args]
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise FFmpegError(f"ffmpeg gagal ({proc.returncode}): {proc.stderr.strip()[-2000:]}")
    return proc.stderr


def probe(path: Path) -> dict:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise FFmpegError(f"ffprobe gagal untuk {path}: {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def duration(path: Path) -> float:
    return float(probe(path)["format"]["duration"])


def parse_volumedetect(stderr: str) -> dict[str, float]:
    out = {}
    for key in ("mean_volume", "max_volume"):
        m = re.search(rf"{key}:\s*(-?[\d.]+|-inf) dB", stderr)
        if m:
            out[key] = float("-inf") if m.group(1) == "-inf" else float(m.group(1))
    return out


def escape_filter_path(path: str) -> str:
    """Escape path untuk dipakai di dalam argumen filter (subtitles=..., fontsdir=...)."""
    return path.replace("\\", "/").replace(":", r"\:").replace("'", r"\'").replace(",", r"\,")


def parse_ebur128(stderr: str) -> float | None:
    """Ambil integrated loudness (LUFS) dari ringkasan filter ebur128."""
    m = re.findall(r"I:\s*(-?[\d.]+) LUFS", stderr)
    return float(m[-1]) if m else None


def parse_blackdetect(stderr: str) -> list[tuple[float, float]]:
    return [(float(a), float(b)) for a, b in
            re.findall(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)", stderr)]
