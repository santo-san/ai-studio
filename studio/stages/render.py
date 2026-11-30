"""Tahap 7 — Render: shot -> concat -> subtitle + logo + narasi + musik (ducking) -> MP4 H.264/AAC."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..context import Context
from ..jobs import Job
from ..config import Grade
from ..models import Script, Shot, VisualPlan, VoiceResult
from ..render import ffmpeg, sfx, templates
from ..render.effects import shot_filter
from ..render.subtitles import Layout, build_cover_ass

NAME = "render"
OUTPUT = "render/final.mp4"
MUSIC_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".aac", ".flac"}


def pick_music(music_dir: Path, seed: str) -> Path | None:
    if not music_dir.is_dir():
        return None
    files = sorted(p for p in music_dir.iterdir() if p.suffix.lower() in MUSIC_EXT)
    if not files:
        return None
    return files[int(hashlib.sha1(seed.encode()).hexdigest(), 16) % len(files)]


def render_shot(ctx: Context, job: Job, shot: Shot, grade: Grade | None = None,
                motion: templates.Motion | None = None, whip_in: bool = False,
                whip_out: bool = False) -> Path:
    s = ctx.settings
    motion = motion or templates.Motion()
    out = job.path(f"render/shots/shot_{shot.index:03d}.mp4")
    vf = shot_filter(W=s.video.width, H=s.video.height, fps=s.video.fps, index=shot.index,
                     duration=shot.duration, stop_motion=s.visual.stop_motion,
                     stop_motion_fps=s.visual.stop_motion_fps, jitter_px=s.visual.jitter_px,
                     grade=grade or s.brand.grade, kind=shot.kind, punch_in=motion.punch_in,
                     whip_in=motion.whip and whip_in, whip_out=motion.whip and whip_out)
    n_frames = round(shot.duration * s.video.fps)
    if shot.kind == "image":
        inp = ["-loop", "1", "-framerate", str(s.video.fps), "-i", shot.path]
    else:
        inp = ["-stream_loop", "-1", "-ss", f"{shot.source_offset:.2f}", "-i", shot.path]
    ffmpeg.run([*inp, "-vf", vf, "-an", "-frames:v", str(n_frames), "-r", str(s.video.fps),
                "-c:v", "libx264", "-preset", s.render.preset, "-crf", "18", "-pix_fmt", "yuv420p",
                str(out)])
    return out


def build_final_args(ctx: Context, job: Job, total: float, music: Path | None, logo: Path | None,
                     sfx_track: Path | None = None) -> list[str]:
    s = ctx.settings
    r = s.render
    fonts = ffmpeg.escape_filter_path(str(s.fonts_dir))
    args = ["-i", "render/video.mp4", "-i", "audio/narration.wav"]
    idx = 2
    music_idx = logo_idx = None
    if music:
        args += ["-stream_loop", "-1", "-i", str(music)]
        music_idx, idx = idx, idx + 1
    if logo:
        args += ["-i", str(logo)]
        logo_idx, idx = idx, idx + 1
    sfx_idx = None
    if sfx_track:
        args += ["-i", str(sfx_track)]
        sfx_idx = idx

    vf = f"[0:v]subtitles=filename=subs/subtitles.ass:fontsdir={fonts}[vs]"
    vout = "[vs]"
    if logo_idx is not None:
        L = Layout.of(s.brand, s.video.width, s.video.height)
        w = int(s.video.width * 0.16)
        vf += (f";[{logo_idx}:v]scale={w}:-1,format=rgba,colorchannelmixer=aa={s.brand.watermark.opacity}[lg]"
               f";[vs][lg]overlay=x={L.left}:y={L.top}[vl]")
        vout = "[vl]"

    norm = (f"loudnorm=I={r.loudness_lufs}:TP=-1.5:LRA=11,aresample=48000,"
            "aformat=sample_fmts=fltp:channel_layouts=stereo")
    fmt = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    narr = f"[1:a]{fmt}" + (f",{r.voice_fx}" if r.voice_fx else "") + ",apad"
    mix = ["[narr]"]
    af = ""
    if music_idx is not None:
        m = s.music
        af += f"{narr},asplit=2[narr][key];[{music_idx}:a]{fmt},volume={m.volume_db}dB[mus];"
        if m.duck:
            af += "[mus][key]sidechaincompress=threshold=0.03:ratio=10:attack=15:release=350[bed];"
        else:
            af += "[key]anullsink;[mus]anull[bed];"
        mix.append("[bed]")
    else:
        af += f"{narr}[narr];"
    if sfx_idx is not None:
        af += f"[{sfx_idx}:a]{fmt},volume={s.sfx.volume_db}dB[fx];"
        mix.append("[fx]")
    if len(mix) > 1:
        af += f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,{norm}[a]"
    else:
        af += f"[narr]{norm}[a]"

    return [*args, "-filter_complex", f"{vf};{af}", "-map", vout, "-map", "[a]",
            "-t", f"{total:.3f}", "-r", str(s.video.fps),
            "-c:v", "libx264", "-preset", r.preset, "-crf", str(r.crf),
            "-maxrate", r.max_bitrate, "-bufsize", r.buffer_size, "-profile:v", "high",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", r.audio_bitrate, "-ar", "48000",
            "-movflags", "+faststart", OUTPUT]


def render_cover(ctx: Context, job: Job, script: Script, total: float) -> Path:
    s = ctx.settings
    t = min(1.5, total / 3)
    ffmpeg.run(["-ss", f"{t:.2f}", "-i", "render/video.mp4", "-frames:v", "1", "render/cover_base.png"], cwd=job.root)
    job.path("render/cover.ass").write_text(
        build_cover_ass(script.cover_text, s.brand, s.video.width, s.video.height), encoding="utf-8")
    fonts = ffmpeg.escape_filter_path(str(s.fonts_dir))
    ffmpeg.run(["-i", "render/cover_base.png", "-vf",
                f"eq=brightness=-0.06:saturation=1.1,subtitles=filename=render/cover.ass:fontsdir={fonts}",
                "-frames:v", "1", "-q:v", "2", "render/cover.jpg"], cwd=job.root)
    return job.root / "render/cover.jpg"


def run(ctx: Context, job: Job) -> str:
    ffmpeg.require()
    s = ctx.settings
    plan = job.read_model("visuals/plan.json", VisualPlan)
    script = job.read_model("script.json", Script)
    voice = job.read_model("audio/voice.json", VoiceResult)
    tpl = templates.load(script.format)
    grade = tpl.apply_grade(s.brand.grade)
    total = plan.total_duration

    done = 0
    shots = plan.shots

    def _one(i: int) -> Path:
        nonlocal done
        shot = shots[i]
        # whip hanya di pergantian adegan (selaras SFX whoosh), bukan di setiap potongan
        w_in = i > 0 and shots[i - 1].scene != shot.scene
        w_out = i + 1 < len(shots) and shots[i + 1].scene != shot.scene
        p = render_shot(ctx, job, shot, grade, tpl.motion, whip_in=w_in, whip_out=w_out)
        done += 1
        ctx.progress(70 * done / len(plan.shots), f"Render shot {done}/{len(plan.shots)}")
        return p

    with ThreadPoolExecutor(max_workers=max(1, s.render.workers)) as pool:
        shot_files = list(pool.map(_one, range(len(shots))))

    lst = job.path("render/shots.txt")
    # concat demuxer membaca path relatif terhadap lokasi file list (render/)
    lst.write_text("".join(f"file 'shots/{p.name}'\n" for p in shot_files), encoding="utf-8")
    ffmpeg.run(["-f", "concat", "-safe", "0", "-i", "render/shots.txt", "-c", "copy",
                "-movflags", "+faststart", "render/video.mp4"], cwd=job.root)
    ctx.progress(75, "Menggabungkan audio, subtitle, dan brand")

    music = pick_music(s.path(s.music.dir), job.id) if s.music.enabled else None
    logo_cfg = s.brand.watermark.logo
    logo = s.path(logo_cfg) if logo_cfg and s.path(logo_cfg).exists() else None
    sfx_track = None
    if s.sfx.enabled:
        events = sfx.plan_events(voice, script, pops=tpl.sfx_pops, max_pops=s.sfx.max_pops)
        sfx_track = sfx.build_track(events, sfx.ensure_defaults(s.path(s.sfx.dir), s.cache_dir),
                                    job.path("render/sfx.wav"), total)
    ffmpeg.run(build_final_args(ctx, job, total, music, logo,
                                sfx_track.relative_to(job.root) if sfx_track else None), cwd=job.root)

    ctx.progress(92, "Membuat cover")
    render_cover(ctx, job, script, total)
    job.write_json("render/render.json", {"template": tpl.name,
                                          "motion": tpl.motion.model_dump(), "sfx": bool(sfx_track),
                                          "music": str(music) if music else None,
                                          "logo": str(logo) if logo else None, "total": total})
    ctx.emit("artifact", kind="video", preview=OUTPUT)
    return OUTPUT
