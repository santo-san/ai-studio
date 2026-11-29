from studio.models import VoiceResult, WordTiming, SceneTiming
from studio.providers.llm.fake import SAMPLE_SCRIPT
from studio.render.subtitles import (Layout, ass_color, ass_time, build_cover_ass, build_video_ass,
                                     chunk_words)


def W(text, s, e, scene=0):
    return WordTiming(text=text, start=s, end=e, scene=scene)


def test_ass_color_and_time():
    assert ass_color("#FFC93C") == "&H003CC9FF"
    assert ass_color("#000000", 1.0) == "&HFF000000"
    assert ass_time(3723.456) == "1:02:03.46"


def test_chunking_respects_limits_and_breaks():
    words = [W("Ada", 0, .2), W("hewan", .2, .5), W("yang", .5, .7), W("punya", .7, 1), W("tiga", 1, 1.2),
             W("jantung.", 1.2, 1.6), W("Namanya", 1.8, 2.2, 1), W("gurita.", 2.2, 2.6, 1)]
    chunks = chunk_words(words, max_words=4, max_chars=16)
    for c in chunks:
        assert len(c) <= 4
        assert len(" ".join(w.text for w in c)) <= 16 or len(c) == 1
        assert len({w.scene for w in c}) == 1
    assert any(c[-1].text == "jantung." for c in chunks)


def test_layout_safe_zone():
    from studio.config import ROOT, load_settings
    brand = load_settings(ROOT / "config" / "config.example.yaml").brand
    L = Layout.of(brand, 1080, 1920)
    assert L.top == 192 and L.bottom == 384
    assert L.right > L.left  # sisi kanan lebih lebar untuk tombol UI
    assert L.cx < 540


def _voice():
    words, scenes, t = [], [], 0.0
    for i, sc in enumerate(SAMPLE_SCRIPT.scenes):
        start = t
        for w in sc.narration.split():
            words.append(W(w, round(t, 2), round(t + .3, 2), i))
            t += .35
        scenes.append(SceneTiming(index=i, start=start, end=t))
        t += .1
    return VoiceResult(provider="fake", voice="v", rate="+0%", duration=t, scenes=scenes, words=words)


def test_video_ass_contains_layers_and_safe_positions(settings):
    v = _voice()
    ass = build_video_ass(v, SAMPLE_SCRIPT, settings.brand, 1080, 1920, v.duration + 1.2)
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert ass.count(",Hook,") == 1 and ass.count(",CTA,") == 1 and ass.count(",Brand,") == 1
    n_sub = sum(1 for line in ass.splitlines() if ",Sub," in line and line.startswith("Dialogue"))
    assert n_sub == len(v.words)  # satu event per kata aktif (karaoke)
    accent = ass_color(settings.brand.colors.accent)
    assert accent in ass
    # Style Sub: MarginV menempatkan subtitle di atas zona bawah 20%
    sub_style = next(l for l in ass.splitlines() if l.startswith("Style: Sub"))
    margin_v = int(sub_style.split(",")[-2])
    assert margin_v >= 1920 * settings.brand.safe_zone.bottom_pct / 100


def test_keyword_highlight_and_cover(settings):
    v = _voice()
    ass = build_video_ass(v, SAMPLE_SCRIPT, settings.brand, 1080, 1920, v.duration + 1)
    accent = ass_color(settings.brand.colors.accent)
    assert f"{{\\c{accent}}}tembaga," in ass
    cover = build_cover_ass("Jantungnya ADA TIGA", settings.brand, 1080, 1920)
    assert f"{{\\c{accent}}}ADA" in cover and "JANTUNGNYA" in cover
