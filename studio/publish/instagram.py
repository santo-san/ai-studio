"""Upload Instagram Reels lewat Instagram Graph API (resumable upload, tidak perlu URL video publik).

.env: INSTAGRAM_USER_ID (ID akun Instagram Business/Creator), INSTAGRAM_ACCESS_TOKEN (izin
instagram_content_publish + instagram_basic/insights). Alur: buat container REELS -> unggah file ke rupload ->
tunggu status FINISHED -> media_publish.

API Instagram belum punya kolom label "AI info"; pengungkapan AI ditulis di caption (lihat publish.ai_disclosure).
"""

from __future__ import annotations

import time

import httpx

from ..config import secret
from .base import Post, PublishError, PublishResult

sleep = time.sleep  # di-patch di test


class InstagramPublisher:
    name = "instagram"

    def __init__(self, version: str = "v23.0", host: str = "graph.facebook.com", share_to_feed: bool = True,
                 client: httpx.Client | None = None, poll_seconds: float = 5, max_wait: float = 600):
        self.version = version
        self.base = f"https://{host}/{version}"
        self.share_to_feed = share_to_feed
        self.client = client or httpx.Client(timeout=httpx.Timeout(60, write=600))
        self.user_id = secret("INSTAGRAM_USER_ID")
        self.token = secret("INSTAGRAM_ACCESS_TOKEN")
        self.poll_seconds = poll_seconds
        self.max_wait = max_wait

    @property
    def configured(self) -> bool:
        return bool(self.user_id and self.token)

    def _check(self, r: httpx.Response, what: str) -> dict:
        try:
            body = r.json()
        except Exception:
            body = {}
        if r.status_code < 300 and "error" not in body:
            return body
        err = body.get("error", {}) if isinstance(body, dict) else {}
        code = err.get("code")
        msg = (err.get("message") or r.text[:200]).replace(self.token or "\0", "***")
        # 190 = token kedaluwarsa/tidak sah, 10/200 = izin kurang: tidak sembuh dengan diulang
        retryable = code not in (190, 10, 200, 100) and (r.status_code >= 500 or code in (1, 2, 4, 17, 32, 613, 9004))
        raise PublishError(f"Instagram {what} gagal ({r.status_code}, kode {code}): {msg}", retryable=retryable)

    def upload(self, post: Post) -> PublishResult:
        if not self.configured:
            raise PublishError("INSTAGRAM_USER_ID/INSTAGRAM_ACCESS_TOKEN belum diisi di .env", retryable=False)
        r = self.client.post(f"{self.base}/{self.user_id}/media", data={
            "media_type": "REELS", "upload_type": "resumable", "caption": post.caption[:2200],
            "share_to_feed": "true" if self.share_to_feed else "false", "access_token": self.token})
        container = self._check(r, "buat container")["id"]
        data = post.video.read_bytes()
        r = self.client.post(f"https://rupload.facebook.com/ig-api-upload/{self.version}/{container}", content=data,
                             headers={"Authorization": f"OAuth {self.token}", "offset": "0",
                                      "file_size": str(len(data))})
        self._check(r, "unggah video")
        waited = 0.0
        while True:
            st = self._check(self.client.get(f"{self.base}/{container}", params={
                "fields": "status_code,status", "access_token": self.token}), "cek status")
            code = st.get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise PublishError(f"Instagram menolak video: {st.get('status', code)}", retryable=code == "EXPIRED")
            if waited >= self.max_wait:
                raise PublishError("Instagram terlalu lama memproses video")
            sleep(self.poll_seconds)
            waited += self.poll_seconds
        media_id = self._check(self.client.post(f"{self.base}/{self.user_id}/media_publish", data={
            "creation_id": container, "access_token": self.token}), "publish")["id"]
        url = ""
        try:
            url = self._check(self.client.get(f"{self.base}/{media_id}", params={
                "fields": "permalink", "access_token": self.token}), "permalink").get("permalink", "")
        except PublishError:
            pass
        return PublishResult("instagram", media_id, url)

    def views(self, remote_id: str) -> int | None:
        body = self._check(self.client.get(f"{self.base}/{remote_id}/insights", params={
            "metric": "views", "access_token": self.token}), "insights")
        for m in body.get("data", []):
            vals = m.get("values") or [{}]
            if m.get("name") == "views":
                return int(vals[0].get("value") or m.get("total_value", {}).get("value") or 0)
        return None
