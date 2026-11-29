"""Sound effect ringan untuk penekanan: whoosh saat ganti adegan, pop saat kata kunci muncul.

File default dibuat secara prosedural dengan ffmpeg (orisinal, tanpa masalah lisensi).
Ganti dengan file sendiri bernama whoosh.wav / pop.wav di folder sfx jika mau.
"""

from __future__ import annotations

from pathlib import Path

from ..models import Script, VoiceResult
from ..render.subtitles import keyword_set, norm_word
from . import ffmpeg

DEFAULTS = {
    "whoosh.wav": ("anoisesrc=d=0.45:c=pink:a=0.5,highpass=f=500,lowpass=f=5000,"
                   "afade=t=in:d=0.22,afade=t=out:st=0.22:d=0.23"),
    "pop.wav": "sine=f=880:d=0.09,afade=t=out:st=0.01:d=0.08,volume=0.7",
}


def ensure_defaults(user_dir: Path, cache_dir: Path) -> dict[str, Path]:
    """File milik pengguna di `user_dir` diutamakan; jika tidak ada, buat default di cache."""
    out = {}
    for name, src in DEFAULTS.items():
        p = user_dir / name
        if not p.exists():
            p = cache_dir / "sfx" / name
            if not p.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                ffmpeg.run(["-f", "lavfi", "-i", src, "-ac", "1", "-ar", "48000", str(p)])
        out[name.split(".")[0]] = p
    return out


def plan_events(voice: VoiceResult, script: Script, *, pops: bool, max_pops: int) -> list[tuple[str, float]]:
    events: list[tuple[str, float]] = []
    for sc in voice.scenes[1:]:
        events.append(("whoosh", max(0.0, sc.start - 0.18)))
    if pops:
        kws = keyword_set(script)
        seen: set[int] = set()
        for w in voice.words:
            if len([e for e in events if e[0] == "pop"]) >= max_pops:
                break
            if w.scene not in seen and norm_word(w.text) in kws.get(w.scene, set()):
                seen.add(w.scene)
                events.append(("pop", w.start))
    return sorted(events, key=lambda e: e[1])


def build_track(events: list[tuple[str, float]], files: dict[str, Path], out: Path, total: float) -> Path | None:
    if not events:
        return None
    args: list[str] = []
    used = sorted({k for k, _ in events})
    for k in used:
        args += ["-i", str(files[k])]
    idx = {k: i for i, k in enumerate(used)}
    counts = {k: sum(1 for e in events if e[0] == k) for k in used}
    parts = []
    labels = []
    # asplit agar satu file bisa dipakai berkali-kali
    for k in used:
        n = counts[k]
        outs = "".join(f"[{k}{j}]" for j in range(n))
        parts.append(f"[{idx[k]}:a]asplit={n}{outs}" if n > 1 else f"[{idx[k]}:a]anull{outs}")
    used_n = {k: 0 for k in used}
    for i, (k, t) in enumerate(events):
        j = used_n[k]
        used_n[k] += 1
        ms = int(t * 1000)
        parts.append(f"[{k}{j}]adelay={ms}|{ms}[e{i}]")
        labels.append(f"[e{i}]")
    parts.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0,apad=whole_dur={total:.3f}[s]")
    ffmpeg.run([*args, "-filter_complex", ";".join(parts), "-map", "[s]", "-t", f"{total:.3f}", "-ac", "1", "-ar", "48000", str(out)])
    return out
