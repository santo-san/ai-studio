"""Upload YouTube Shorts lewat YouTube Data API v3 (OAuth refresh token, resumable upload, tanpa SDK Google).

.env: YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN (dapatkan lewat `python -m studio youtube-auth`).
Video vertikal <= 3 menit otomatis menjadi Shorts. `status.containsSyntheticMedia=true` = label konten AI/sintetis.
Kuota default 10.000 unit/hari; satu upload ~1.600 unit, jadi cukup untuk 1-2 video per hari.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode

import httpx

from ..config import secret
from .base import Post, PublishError, PublishResult

TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
REDIRECT_URI = "http://localhost:8090"


def clean_title(title: str) -> str:
    t = re.sub(r"[<>]", "", title).strip()
    if "#shorts" not in t.lower() and len(t) <= 90:
        t += " #Shorts"
    return t[:100]


def clean_tags(tags: list[str], limit: int = 450) -> list[str]:
    """YouTube membatasi total panjang tag ~500 karakter dan menolak < >."""
    out, total = [], 0
    for t in tags:
        t = re.sub(r"[<>,#]", "", t).strip()
        if not t or t in out:
            continue
        cost = len(t) + (2 if " " in t else 0) + 1
        if total + cost > limit:
            break
        out.append(t)
        total += cost
    return out


def auth_url(client_id: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id, "redirect_uri": REDIRECT_URI, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent"})


def exchange_code(client_id: str, client_secret: str, code: str, client: httpx.Client | None = None) -> str:
    """Tukar kode otorisasi menjadi refresh token."""
    c = client or httpx.Client(timeout=30)
    r = c.post(TOKEN_URL, data={"client_id": client_id, "client_secret": client_secret, "code": code,
                                "grant_type": "authorization_code", "redirect_uri": REDIRECT_URI})
    if r.status_code != 200:
        raise PublishError(f"Gagal menukar kode: {r.text[:300]}", retryable=False)
    token = r.json().get("refresh_token")
    if not token:
        raise PublishError("Google tidak mengirim refresh_token; cabut akses aplikasi di akun Google lalu ulangi.",
                           retryable=False)
    return token


class YouTubePublisher:
    name = "youtube"

    def __init__(self, privacy: str = "public", category: str = "27", client: httpx.Client | None = None):
        self.privacy = privacy
        self.category = category
        self.client = client or httpx.Client(timeout=httpx.Timeout(60, write=600))
        self.client_id = secret("YOUTUBE_CLIENT_ID")
        self.client_secret = secret("YOUTUBE_CLIENT_SECRET")
        self.refresh_token = secret("YOUTUBE_REFRESH_TOKEN")
        self._token: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.refresh_token)

    def _access_token(self) -> str:
        if self._token:
            return self._token
        if not self.configured:
            raise PublishError("YOUTUBE_CLIENT_ID/SECRET/REFRESH_TOKEN belum diisi di .env", retryable=False)
        r = self.client.post(TOKEN_URL, data={"client_id": self.client_id, "client_secret": self.client_secret,
                                              "refresh_token": self.refresh_token, "grant_type": "refresh_token"})
        if r.status_code in (400, 401):
            raise PublishError(f"Refresh token YouTube ditolak ({r.json().get('error', '')}); jalankan youtube-auth lagi",
                               retryable=False)
        r.raise_for_status()
        self._token = r.json()["access_token"]
        return self._token

    def _headers(self, **extra: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._access_token()}", **extra}

    def _check(self, r: httpx.Response, what: str) -> None:
        if r.status_code < 300:
            return
        try:
            err = r.json().get("error", {})
            reason = (err.get("errors") or [{}])[0].get("reason", "") or err.get("status", "")
            msg = err.get("message", r.text[:200])
        except Exception:
            reason, msg = "", r.text[:200]
        retryable = r.status_code >= 500 or r.status_code == 429 or reason in ("rateLimitExceeded", "backendError")
        if reason == "quotaExceeded":
            msg = "kuota harian YouTube API habis; coba lagi besok"
        raise PublishError(f"YouTube {what} gagal ({r.status_code} {reason}): {msg}", retryable=retryable)

    def upload(self, post: Post) -> PublishResult:
        body = {
            "snippet": {"title": clean_title(post.title), "description": post.description[:4900],
                        "tags": clean_tags(post.tags), "categoryId": self.category,
                        "defaultLanguage": "id", "defaultAudioLanguage": "id"},
            "status": {"privacyStatus": self.privacy, "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": True, "embeddable": True},
        }
        size = post.video.stat().st_size
        r = self.client.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, json=body,
                             headers=self._headers(**{"X-Upload-Content-Length": str(size),
                                                      "X-Upload-Content-Type": "video/mp4"}))
        self._check(r, "init upload")
        location = r.headers.get("location")
        if not location:
            raise PublishError("YouTube tidak mengembalikan URL upload")
        with open(post.video, "rb") as f:
            r = self.client.put(location, content=f.read(), headers=self._headers(**{"Content-Type": "video/mp4"}))
        self._check(r, "upload video")
        vid = r.json()["id"]
        if post.cover and post.cover.exists():
            try:  # thumbnail kustom butuh kanal terverifikasi; Shorts sering mengabaikannya
                tr = self.client.post(THUMB_URL, params={"videoId": vid}, content=post.cover.read_bytes(),
                                      headers=self._headers(**{"Content-Type": "image/jpeg"}))
                self._check(tr, "thumbnail")
            except PublishError:
                pass
        return PublishResult("youtube", vid, f"https://youtube.com/shorts/{vid}")

    def views(self, remote_id: str) -> int | None:
        r = self.client.get(VIDEOS_URL, params={"part": "statistics", "id": remote_id}, headers=self._headers())
        self._check(r, "statistik")
        items = r.json().get("items") or []
        if not items:
            return None
        return int(items[0].get("statistics", {}).get("viewCount", 0))
