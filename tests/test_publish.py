"""M7: upload YouTube & Instagram (HTTP di-mock dengan respx), alur approve -> publish, statistik views."""

import json

import httpx
import pytest
import respx

from studio import publish as pub
from studio import service
from studio.jobs import Job
from studio.providers.llm.fake import SAMPLE_SCRIPT
from studio.publish import instagram as ig_mod
from studio.publish.base import Post, PublishError, PublishResult
from studio.publish.instagram import InstagramPublisher
from studio.publish.youtube import YouTubePublisher, clean_tags, clean_title, exchange_code


@pytest.fixture
def yt_env(monkeypatch):
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "cid")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "csec")
    monkeypatch.setenv("YOUTUBE_REFRESH_TOKEN", "rt")


@pytest.fixture
def ig_env(monkeypatch):
    monkeypatch.setenv("INSTAGRAM_USER_ID", "1789")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "igtoken")
    monkeypatch.setattr(ig_mod, "sleep", lambda s: None)


@pytest.fixture
def post(tmp_path):
    v = tmp_path / "video.mp4"
    v.write_bytes(b"VIDEO" * 10)
    c = tmp_path / "cover.jpg"
    c.write_bytes(b"JPG")
    return Post(video=v, cover=c, title="Gurita punya tiga jantung", description="desc\n\nKonten AI",
                tags=["gurita", "fakta, unik", "#shorts"], caption="caption #fakta")


def test_title_and_tags_cleaning():
    assert clean_title("Fakta <unik>") == "Fakta unik #Shorts"
    assert clean_title("x" * 120) == "x" * 100
    assert clean_tags(["a<b>", "a<b>", "fakta unik", "#x", ""]) == ["ab", "fakta unik", "x"]
    assert len(",".join(clean_tags([f"tag{i:03d}" for i in range(200)]))) < 500


@respx.mock
def test_youtube_upload(yt_env, post):
    token = respx.post("https://oauth2.googleapis.com/token").respond(200, json={"access_token": "at"})
    init = respx.post("https://www.googleapis.com/upload/youtube/v3/videos").respond(
        200, headers={"Location": "https://upload.example/session1"})
    put = respx.put("https://upload.example/session1").respond(200, json={"id": "abc123"})
    thumb = respx.post("https://www.googleapis.com/upload/youtube/v3/thumbnails/set").respond(403, json={
        "error": {"message": "not verified", "errors": [{"reason": "forbidden"}]}})
    res = YouTubePublisher(privacy="unlisted").upload(post)
    assert res == PublishResult("youtube", "abc123", "https://youtube.com/shorts/abc123")
    assert token.call_count == 1 and thumb.called  # thumbnail gagal tidak menggagalkan upload
    body = json.loads(init.calls[0].request.content)
    assert body["status"]["containsSyntheticMedia"] is True  # label konten AI
    assert body["status"]["privacyStatus"] == "unlisted" and body["status"]["selfDeclaredMadeForKids"] is False
    assert body["snippet"]["title"].endswith("#Shorts") and body["snippet"]["tags"] == ["gurita", "fakta unik", "shorts"]
    req = init.calls[0].request
    assert req.headers["authorization"] == "Bearer at" and req.headers["x-upload-content-length"] == "50"
    assert put.calls[0].request.content == post.video.read_bytes()


@respx.mock
def test_youtube_errors(yt_env, post):
    respx.post("https://oauth2.googleapis.com/token").respond(200, json={"access_token": "at"})
    respx.post("https://www.googleapis.com/upload/youtube/v3/videos").respond(403, json={
        "error": {"message": "quota", "errors": [{"reason": "quotaExceeded"}]}})
    with pytest.raises(PublishError) as e:
        YouTubePublisher().upload(post)
    assert "kuota" in str(e.value) and not e.value.retryable


@respx.mock
def test_youtube_bad_refresh_token_and_views(yt_env):
    respx.post("https://oauth2.googleapis.com/token").respond(400, json={"error": "invalid_grant"})
    with pytest.raises(PublishError) as e:
        YouTubePublisher().views("abc")
    assert not e.value.retryable and "youtube-auth" in str(e.value)


@respx.mock
def test_youtube_views_and_exchange(yt_env):
    respx.post("https://oauth2.googleapis.com/token").respond(200, json={"access_token": "at", "refresh_token": "new"})
    respx.get("https://www.googleapis.com/youtube/v3/videos").respond(200, json={
        "items": [{"statistics": {"viewCount": "1234"}}]})
    assert YouTubePublisher().views("abc") == 1234
    assert exchange_code("cid", "csec", "kode") == "new"


def test_youtube_not_configured(monkeypatch, post):
    for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    yt = YouTubePublisher()
    assert not yt.configured
    with pytest.raises(PublishError):
        yt.upload(post)


@respx.mock
def test_instagram_reels_upload(ig_env, post):
    base = "https://graph.facebook.com/v23.0"
    create = respx.post(f"{base}/1789/media").respond(200, json={"id": "c1"})
    up = respx.post("https://rupload.facebook.com/ig-api-upload/v23.0/c1").respond(200, json={"success": True})
    status = respx.get(f"{base}/c1").mock(side_effect=[
        httpx.Response(200, json={"status_code": "IN_PROGRESS"}),
        httpx.Response(200, json={"status_code": "FINISHED"})])
    publish = respx.post(f"{base}/1789/media_publish").respond(200, json={"id": "m9"})
    respx.get(f"{base}/m9").respond(200, json={"permalink": "https://www.instagram.com/reel/XYZ/"})
    res = InstagramPublisher().upload(post)
    assert res == PublishResult("instagram", "m9", "https://www.instagram.com/reel/XYZ/")
    form = dict(x.split("=", 1) for x in create.calls[0].request.content.decode().split("&"))
    assert form["media_type"] == "REELS" and form["upload_type"] == "resumable" and form["share_to_feed"] == "true"
    h = up.calls[0].request.headers
    assert h["authorization"] == "OAuth igtoken" and h["file_size"] == "50" and h["offset"] == "0"
    assert status.call_count == 2 and "creation_id=c1" in publish.calls[0].request.content.decode()


@respx.mock
def test_instagram_errors(ig_env, post):
    base = "https://graph.facebook.com/v23.0"
    respx.post(f"{base}/1789/media").respond(400, json={"error": {"code": 190, "message": "token igtoken expired"}})
    with pytest.raises(PublishError) as e:
        InstagramPublisher().upload(post)
    assert not e.value.retryable and "igtoken" not in str(e.value)  # token disensor


@respx.mock
def test_instagram_processing_error_and_views(ig_env, post):
    base = "https://graph.facebook.com/v23.0"
    respx.post(f"{base}/1789/media").respond(200, json={"id": "c1"})
    respx.post("https://rupload.facebook.com/ig-api-upload/v23.0/c1").respond(200, json={"success": True})
    respx.get(f"{base}/c1").respond(200, json={"status_code": "ERROR", "status": "Error: video too short"})
    with pytest.raises(PublishError, match="too short"):
        InstagramPublisher().upload(post)
    respx.get(f"{base}/m9/insights").respond(200, json={"data": [{"name": "views", "values": [{"value": 321}]}]})
    assert InstagramPublisher().views("m9") == 321


# ---------------------------------------------------------------- alur service
class FakePublisher:
    configured = True

    def __init__(self, name, fail=None):
        self.name = name
        self.fail = list(fail or [])
        self.uploads = []

    def upload(self, post):
        if self.fail:
            raise self.fail.pop(0)
        self.uploads.append(post)
        return PublishResult(self.name, f"{self.name}-id", f"https://{self.name}.example/v")

    def views(self, remote_id):
        return 100 if self.name == "youtube" else 50


class TG:
    def __init__(self):
        self.msgs = []

    def send(self, text):
        self.msgs.append(text)


def _ready_job(ctx, status="approved"):
    q = service.make_queue(ctx)
    job = Job.create(ctx.settings.jobs_dir)
    q.enqueue(job.id)
    out = ctx.settings.outbox_dir / job.id
    out.mkdir(parents=True)
    (out / "video.mp4").write_bytes(b"v")
    (out / "metadata.json").write_text(SAMPLE_SCRIPT.meta.model_dump_json())
    q.set_status(job.id, status)
    ctx.db.add_hooks(job.id, "gurita", ["a", "b"], 0, 8.5)
    return q, job.id


def test_publish_job_success_and_stats(ctx):
    q, jid = _ready_job(ctx)
    yt, ig = FakePublisher("youtube"), FakePublisher("instagram")
    tg = TG()
    assert pub.publish_pending(ctx, q, tg, {"youtube": yt, "instagram": ig}) == ["published"]
    assert q.get(jid).status == "published"
    p = yt.uploads[0]
    assert ctx.settings.publish.ai_disclosure in p.description and ctx.settings.publish.ai_disclosure in p.caption
    assert "#shorts" in p.caption and p.title == SAMPLE_SCRIPT.meta.youtube_title
    assert "youtube.example" in tg.msgs[-1] and len(pub.publications(ctx, jid)) == 2
    from studio.web.office import employee_states
    assert employee_states(ctx.db)["publish"]["status"] == "done"

    assert pub.refresh_stats(ctx, {"youtube": yt, "instagram": ig}) == 2
    with ctx.db.conn() as c:
        assert c.execute("SELECT views FROM hooks WHERE job_id=? AND chosen=1", (jid,)).fetchone()[0] == 150
    assert ctx.db.best_hooks(1) == ["a"]


def test_publish_retry_does_not_duplicate(ctx):
    q, jid = _ready_job(ctx)
    yt = FakePublisher("youtube")
    ig = FakePublisher("instagram", fail=[PublishError("timeout", retryable=True)])
    pubs = {"youtube": yt, "instagram": ig}
    assert pub.publish_job(ctx, q, jid, None, pubs) == "approved"
    assert q.get(jid).next_attempt_at  # dijadwalkan ulang
    assert pub.publish_pending(ctx, q, None, pubs) == []  # belum waktunya
    assert pub.publish_job(ctx, q, jid, None, pubs) == "published"
    assert len(yt.uploads) == 1 and len(ig.uploads) == 1  # YouTube tidak diunggah dua kali


def test_publish_non_retryable_fails(ctx):
    q, jid = _ready_job(ctx)
    tg = TG()
    yt = FakePublisher("youtube", fail=[PublishError("token salah", retryable=False)])
    assert pub.publish_job(ctx, q, jid, tg, {"youtube": yt}) == "publish_failed"
    assert q.get(jid).status == "publish_failed" and "token salah" in tg.msgs[-1]
    from studio.web.office import employee_states
    assert employee_states(ctx.db)["publish"]["status"] == "error"


def test_publish_gives_up_after_max_attempts(ctx):
    q, jid = _ready_job(ctx)
    yt = FakePublisher("youtube", fail=[PublishError("500", retryable=True)] * 3)
    statuses = [pub.publish_job(ctx, q, jid, None, {"youtube": yt}) for _ in range(3)]
    assert statuses == ["approved", "approved", "publish_failed"]


def test_publish_disabled_is_noop(ctx):
    q, jid = _ready_job(ctx)
    assert not ctx.settings.publish.enabled
    assert pub.publish_pending(ctx, q, None) == []
    assert pub.make_publishers(ctx) == {}
    assert q.get(jid).status == "approved"


def test_make_publishers_from_config(ctx):
    ctx.settings.publish.youtube = True
    ctx.settings.publish.instagram = True
    names = {k: type(v).__name__ for k, v in pub.make_publishers(ctx).items()}
    assert names == {"youtube": "YouTubePublisher", "instagram": "InstagramPublisher"}


def test_auto_mode_skips_approval(small_settings, monkeypatch):
    from studio.context import Context
    from studio.models import QCReport
    small_settings.publish.mode = "auto"
    small_settings.publish.youtube = True
    ctx = Context.create(small_settings)
    q = service.make_queue(ctx)
    job = Job.create(small_settings.jobs_dir)
    q.enqueue(job.id)

    def fake_run(ctx, job, topic=None, on_stage=None, **kw):
        job.write_model("script.json", SAMPLE_SCRIPT)
        (job.root / "render").mkdir(exist_ok=True)
        (job.root / "render/final.mp4").write_bytes(b"video")
        job.write_model("qc.json", QCReport(passed=True, checks=[], duration=40))

    monkeypatch.setattr(service, "run_job", fake_run)

    class TGS(TG):
        def send_for_approval(self, *a):
            raise AssertionError("mode auto tidak meminta approval")

    service.process_one(ctx, q, TGS())
    assert q.get(job.id).status == "approved"
    yt = FakePublisher("youtube")
    assert pub.publish_pending(ctx, q, None, {"youtube": yt}) == ["published"]


def test_job_detail_shows_publications(ctx, monkeypatch):
    from fastapi.testclient import TestClient

    from studio.web.app import create_app
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    q, jid = _ready_job(ctx)
    pub.publish_job(ctx, q, jid, None, {"youtube": FakePublisher("youtube")})
    d = TestClient(create_app(ctx)).get(f"/api/jobs/{jid}").json()
    assert d["publications"] == [{"platform": "youtube", "url": "https://youtube.example/v", "views": None}]


# ---------------------------------------------------------------- TTS cadangan offline
def test_espeak_tts(monkeypatch, tmp_path):
    from studio.providers.tts import espeak

    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        open(cmd[cmd.index("-w") + 1], "wb").write(b"\0" * 200)
        return type("R", (), {"returncode": 0, "stderr": ""})()

    monkeypatch.setattr(espeak.subprocess, "run", fake_run)
    tts = espeak.EspeakTTS(binary="espeak-ng", default_voice="mb-id1")
    assert tts.synthesize("Halo semua", tmp_path / "a.wav", voice="id-ID-ArdiNeural", rate="+10%") == []
    assert calls[0][:5] == ["espeak-ng", "-v", "mb-id1", "-s", "182"]
    tts.synthesize("Halo", tmp_path / "b.wav", voice="id", rate="")
    assert calls[1][2] == "id" and espeak.parse_rate("-50%") == 82


def test_voice_stage_falls_back(ctx, job, monkeypatch):
    from studio.providers import factory
    from studio.providers.tts.fake import FakeTTS
    from studio.stages import voice

    class Broken:
        name = "edge"

        def synthesize(self, *a, **k):
            raise RuntimeError("koneksi ditolak")

    ctx.settings.tts.provider = "edge"
    ctx.settings.tts.fallback = "espeak"
    factory.override("tts", "edge", Broken())
    factory.override("tts", "espeak", FakeTTS())
    job.write_model("script.json", SAMPLE_SCRIPT)
    res = voice.synthesize(ctx, job, SAMPLE_SCRIPT, "+0%")
    assert res.provider == "espeak" and res.duration > 5
