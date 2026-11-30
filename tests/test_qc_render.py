from studio.models import SceneTiming, VoiceResult, WordTiming
from studio.render.effects import shot_filter
from studio.render.ffmpeg import escape_filter_path, parse_volumedetect
from studio.stages.qc import evaluate
from studio.stages.render import pick_music
from tests.conftest import requires_ffmpeg


def probe(w=1080, h=1920, dur=40.0, vc="h264", ac="aac"):
    return {"format": {"duration": str(dur)}, "streams": [
        {"codec_type": "video", "codec_name": vc, "pix_fmt": "yuv420p", "width": w, "height": h},
        {"codec_type": "audio", "codec_name": ac}]}


def voice(dur=38.0):
    return VoiceResult(provider="f", voice="v", rate="+0%", duration=dur,
                       scenes=[SceneTiming(index=0, start=0, end=dur)],
                       words=[WordTiming(text="a", start=0.1, end=0.4), WordTiming(text="b", start=0.5, end=dur - .1)])


def test_qc_passes_good_video(settings):
    r = evaluate(settings, probe(), {"mean_volume": -18.0, "max_volume": -1.5}, voice(), True)
    assert r.passed, [c for c in r.checks if not c.passed]


def test_qc_catches_problems(settings):
    r = evaluate(settings, probe(w=720, h=1280, dur=61), {"mean_volume": -60.0, "max_volume": 0.0}, voice(), False)
    failed = {c.name for c in r.checks if not c.passed}
    assert {"durasi", "resolusi", "audio_tidak_kosong", "audio_tidak_clipping", "cover"} <= failed
    assert not r.passed


def test_parse_volumedetect():
    out = parse_volumedetect("[Parsed_volumedetect_0] mean_volume: -17.3 dB\n[x] max_volume: -0.9 dB")
    assert out == {"mean_volume": -17.3, "max_volume": -0.9}


def test_shot_filter_stop_motion(settings):
    vf = shot_filter(W=1080, H=1920, fps=30, index=1, duration=3.0, stop_motion=True,
                     stop_motion_fps=12, jitter_px=3, grade=settings.brand.grade)
    assert "fps=12" in vf and vf.endswith("fps=30,format=yuv420p")
    assert "zoompan" in vf and "sin(" in vf
    smooth = shot_filter(W=1080, H=1920, fps=30, index=0, duration=3.0, stop_motion=False)
    assert "fps=12" not in smooth and "sin(" not in smooth


def test_escape_filter_path():
    assert escape_filter_path("C:\\a,b's") == "C\\:/a\\,b\\'s"


def test_pick_music(tmp_path):
    assert pick_music(tmp_path, "x") is None
    (tmp_path / "a.mp3").write_bytes(b"")
    (tmp_path / "notes.txt").write_text("")
    assert pick_music(tmp_path, "x").name == "a.mp3"


def test_parse_loudness_and_black():
    from studio.render.ffmpeg import parse_blackdetect, parse_ebur128
    log = "Summary:\n  Integrated loudness:\n    I:         -14.2 LUFS\n[blackdetect @ 0x] black_start:0 black_end:1.5 black_duration:1.5"
    assert parse_ebur128(log) == -14.2
    assert parse_blackdetect(log) == [(0.0, 1.5)]


def test_qc_loudness_and_black(settings):
    r = evaluate(settings, probe(), {"mean_volume": -18.0, "max_volume": -1.5}, voice(), True,
                 loudness=-20.5, black=[(0.0, 1.2)])
    failed = {c.name for c in r.checks if not c.passed}
    assert failed == {"loudness", "tanpa_frame_hitam"}


def test_shot_filter_motion_pack():
    from studio.render.effects import whip_frames
    vf = shot_filter(W=1080, H=1920, fps=30, index=2, duration=2.0, stop_motion=False,
                     punch_in=0.1, whip_in=True, whip_out=True)
    assert "1+0.100*pow(" in vf and "avgblur=sizeX=36" in vf and "eq=brightness=0.12" in vf
    assert vf.endswith("format=yuv420p")
    assert whip_frames(30, 2.0, True, True) == "lt(n\\,3)+gte(n\\,57)"
    plain = shot_filter(W=1080, H=1920, fps=30, index=2, duration=2.0, stop_motion=False)
    assert "pow(" not in plain and "avgblur" not in plain
    out_only = shot_filter(W=1080, H=1920, fps=30, index=2, duration=2.0, stop_motion=False, whip_out=True)
    assert "avgblur" in out_only and "eq=brightness=0.12" not in out_only


@requires_ffmpeg
def test_shot_filter_motion_pack_renders(tmp_path):
    import subprocess
    vf = shot_filter(W=270, H=480, fps=30, index=1, duration=1.0, stop_motion=True,
                     punch_in=0.1, whip_in=True, whip_out=True)
    out = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x480:d=2", "-vf", vf,
                    "-frames:v", "30", str(out)], check=True)
    assert out.stat().st_size > 1000
