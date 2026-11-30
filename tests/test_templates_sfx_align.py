import subprocess

import pytest

from studio.models import SceneTiming, VoiceResult, WordTiming
from studio.providers.llm.fake import SAMPLE_SCRIPT
from studio.providers.tts.align import align_words
from studio.render import sfx, templates
from studio.render.subtitles import build_video_ass
from tests.conftest import requires_ffmpeg


def test_templates_load_and_fallback(settings):
    assert set(templates.available()) == {"fakta_cepat", "listicle", "storytelling"}
    assert templates.load("listicle").list_badges
    assert templates.load("tidak_ada").name == "fakta_cepat"
    g = templates.load("storytelling").apply_grade(settings.brand.grade)
    assert g.saturation == 1.0 and settings.brand.grade.saturation != 1.0  # tidak mengubah brand asli


def _voice():
    scenes, words, t = [], [], 0.0
    for i, sc in enumerate(SAMPLE_SCRIPT.scenes):
        st = t
        for w in sc.narration.split():
            words.append(WordTiming(text=w, start=round(t, 2), end=round(t + .3, 2), scene=i))
            t += .35
        scenes.append(SceneTiming(index=i, start=st, end=t))
        t += .1
    return VoiceResult(provider="f", voice="v", rate="+0%", duration=t, scenes=scenes, words=words)


def test_listicle_badges_and_label(settings):
    s = SAMPLE_SCRIPT.model_copy(deep=True)
    for i, sc in enumerate(s.scenes[1:4], start=1):
        sc.list_number = i
    ass = build_video_ass(_voice(), s, settings.brand, 1080, 1920, 30, label="TOP", list_badges=True)
    assert ass.count(",Number,") == 3 and "#3" in ass
    assert ",Badge," in ass and "TOP" in ass


def test_sfx_plan_events():
    v = _voice()
    ev = sfx.plan_events(v, SAMPLE_SCRIPT, pops=True, max_pops=3)
    assert sum(1 for k, _ in ev if k == "whoosh") == len(v.scenes) - 1
    assert sum(1 for k, _ in ev if k == "pop") == 3
    assert ev == sorted(ev, key=lambda e: e[1])
    assert not [e for e in sfx.plan_events(v, SAMPLE_SCRIPT, pops=False, max_pops=3) if e[0] == "pop"]


@requires_ffmpeg
def test_sfx_track_renders(tmp_path):
    files = sfx.ensure_defaults(tmp_path / "user", tmp_path / "cache")
    out = sfx.build_track([("whoosh", 0.5), ("pop", 1.0), ("pop", 2.0)], files, tmp_path / "s.wav", 3.0)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(out)], capture_output=True, text=True).stdout)
    assert dur == pytest.approx(3.0, abs=0.05)


def test_align_words_uses_script_spelling_and_interpolates():
    rec = [WordTiming(text="gurita", start=0.0, end=0.4), WordTiming(text="punya", start=0.5, end=0.8),
           WordTiming(text="jantung", start=1.4, end=1.8)]
    out = align_words("Gurita punya tiga jantung.", rec, 2.0)
    assert [w.text for w in out] == ["Gurita", "punya", "tiga", "jantung."]
    assert out[0].start == 0.0 and out[3].start == 1.4
    assert 0.8 <= out[2].start < 1.4  # kata 'tiga' tidak dikenali -> diinterpolasi


def test_motion_pack_per_template():
    from studio.render.templates import Motion
    assert templates.load("fakta_cepat").motion.captions == "pop"
    assert templates.load("listicle").motion.captions == "box"
    calm = templates.load("storytelling").motion
    assert calm.punch_in == 0 and not calm.whip
    assert Motion().captions == "karaoke" and not Motion().progress_bar  # default = perilaku lama


def test_motion_caption_styles(settings):
    from studio.render.templates import Motion
    v = _voice()
    pop = build_video_ass(v, SAMPLE_SCRIPT, settings.brand, 1080, 1920, 30, motion=Motion(captions="pop"))
    assert "\\alpha&HFF&" in pop and "\\frz-4" in pop and ",SubBox," not in pop.split("[Events]")[1]
    first_line = next(line for line in pop.splitlines() if line.startswith("Dialogue: 1,") and ",Sub," in line)
    assert first_line.split(",,")[-1].split("{")[0] == ""  # kata pertama langsung bertag, sisanya disembunyikan
    box = build_video_ass(v, SAMPLE_SCRIPT, settings.brand, 1080, 1920, 30, motion=Motion(captions="box"))
    events = box.split("[Events]")[1]
    assert events.count(",SubBox,") == events.count(",Sub,") > 0
    assert "\\3a&H00&" in events
    karaoke = build_video_ass(v, SAMPLE_SCRIPT, settings.brand, 1080, 1920, 30)
    assert "\\alpha&HFF&" not in karaoke and ",Bar," not in karaoke.split("[Events]")[1]


def test_progress_bar(settings):
    from studio.render.templates import Motion
    ass = build_video_ass(_voice(), SAMPLE_SCRIPT, settings.brand, 1080, 1920, 12.5,
                          motion=Motion(progress_bar=True))
    bar = next(line for line in ass.splitlines() if ",Bar," in line and line.startswith("Dialogue"))
    assert "\\clip(0,0,0,10)" in bar and "\\t(0,12500,\\clip(0,0,1080,10))" in bar and "\\p1" in bar
