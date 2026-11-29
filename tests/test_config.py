from studio.config import ROOT, load_settings


def test_example_config_and_brand_load():
    s = load_settings(ROOT / "config" / "config.example.yaml")
    assert s.video.width == 1080 and s.video.height == 1920
    assert s.llm.task("script").model == "claude-opus-5-5"
    assert s.brand.fonts["heading"].family
    for f in s.brand.fonts.values():
        assert s.path(f.file).exists(), f"font hilang: {f.file}"
    assert s.video.max_seconds < 60


def test_prompts_have_placeholders():
    s = load_settings(ROOT / "config" / "config.example.yaml")
    assert "{topic}" in s.prompt("script")
    assert "{history}" in s.prompt("idea")


def test_unknown_task_gets_default():
    s = load_settings(ROOT / "config" / "config.example.yaml")
    assert s.llm.task("tidak_ada").provider == "anthropic"
