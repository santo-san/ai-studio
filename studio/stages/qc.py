"""Tahap 8 — QC otomatis: durasi, resolusi, codec, audio (kosong/clipping), sinkron subtitle, cover."""

from __future__ import annotations

from ..config import Settings
from ..context import Context
from ..errors import NonRetryable
from ..jobs import Job
from ..models import QCCheck, QCReport, VoiceResult
from ..render import ffmpeg

NAME = "qc"
OUTPUT = "qc.json"


def evaluate(settings: Settings, probe: dict, volume: dict[str, float], voice: VoiceResult,
             cover_exists: bool, platform_limit: float = 60.0, loudness: float | None = None,
             black: list[tuple[float, float]] | None = None) -> QCReport:
    v = settings.video
    streams = probe.get("streams", [])
    vs = next((x for x in streams if x.get("codec_type") == "video"), {})
    au = next((x for x in streams if x.get("codec_type") == "audio"), {})
    dur = float(probe.get("format", {}).get("duration", 0) or 0)
    checks: list[QCCheck] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append(QCCheck(name=name, passed=bool(ok), detail=detail))

    add("durasi", v.min_seconds <= dur < platform_limit, f"{dur:.2f} dtk (min {v.min_seconds}, < {platform_limit})")
    add("resolusi", (vs.get("width"), vs.get("height")) == (v.width, v.height),
        f"{vs.get('width')}x{vs.get('height')} (target {v.width}x{v.height})")
    add("codec_video", vs.get("codec_name") == "h264" and vs.get("pix_fmt") == "yuv420p",
        f"{vs.get('codec_name')} {vs.get('pix_fmt')}")
    add("codec_audio", au.get("codec_name") == "aac", str(au.get("codec_name")))
    mean, peak = volume.get("mean_volume", float("-inf")), volume.get("max_volume", 0.0)
    add("audio_tidak_kosong", mean > -35.0, f"mean {mean:.1f} dB")
    add("audio_tidak_clipping", peak < -0.1, f"peak {peak:.1f} dB")

    words = voice.words
    monotonic = all(words[i].start <= words[i + 1].start for i in range(len(words) - 1))
    inside = bool(words) and words[-1].end <= voice.duration + 0.3 and words[0].start >= 0
    add("subtitle_sinkron", monotonic and inside and dur >= voice.duration - 0.1,
        f"{len(words)} kata, kata terakhir {words[-1].end if words else 0:.2f} dtk, narasi {voice.duration:.2f} dtk, "
        f"sumber timing: {voice.timing_source}")
    add("cover", cover_exists, "render/cover.jpg")
    if loudness is not None:
        target = settings.render.loudness_lufs
        add("loudness", abs(loudness - target) <= 2.0, f"{loudness:.1f} LUFS (target {target})")
    if black is not None:
        add("tanpa_frame_hitam", not black,
            "tidak ada" if not black else ", ".join(f"{a:.1f}-{b:.1f} dtk" for a, b in black))
    return QCReport(passed=all(c.passed for c in checks), checks=checks, duration=dur)


def run(ctx: Context, job: Job) -> QCReport:
    ffmpeg.require()
    final = job.root / "render/final.mp4"
    probe = ffmpeg.probe(final)
    log = ffmpeg.run_capture_stderr([
        "-i", str(final), "-filter_complex",
        "[0:v]blackdetect=d=1.0:pix_th=0.05[v];[0:a]ebur128=framelog=quiet,volumedetect[a]",
        "-map", "[v]", "-map", "[a]", "-f", "null", "-"])
    vol = ffmpeg.parse_volumedetect(log)
    voice = job.read_model("audio/voice.json", VoiceResult)
    report = evaluate(ctx.settings, probe, vol, voice, (job.root / "render/cover.jpg").exists(),
                      loudness=ffmpeg.parse_ebur128(log), black=ffmpeg.parse_blackdetect(log))
    # qc.json hanya ditulis jika lulus, supaya run berikutnya mengulang QC setelah perbaikan
    job.write_model(OUTPUT if report.passed else "qc_failed.json", report)
    failed = [c.name for c in report.checks if not c.passed]
    ctx.emit("artifact", kind="qc", preview="lulus" if report.passed else f"gagal: {', '.join(failed)}")
    if not report.passed:
        raise NonRetryable(f"QC gagal: {', '.join(failed)} (lihat qc.json)")
    return report
