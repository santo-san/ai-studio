"""Notifikasi Telegram: sukses/gagal, video untuk di-approve, ringkasan biaya harian.

Butuh TELEGRAM_BOT_TOKEN dan TELEGRAM_CHAT_ID di .env. Tanpa itu, notifikasi hanya ditulis ke log.
Tombol Approve/Reject dikirim sebagai inline keyboard; jawabannya dibaca lewat getUpdates (polling).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from .config import secret

API = "https://api.telegram.org/bot{token}/{method}"
MAX_VIDEO_BYTES = 49 * 1024 * 1024  # batas upload bot API 50 MB


class Telegram:
    def __init__(self, token: str | None = None, chat_id: str | None = None, client: httpx.Client | None = None,
                 log: Any = None):
        self.token = token or secret("TELEGRAM_BOT_TOKEN")
        self.chat_id = str(chat_id or secret("TELEGRAM_CHAT_ID") or "")
        self.client = client or httpx.Client(timeout=120)
        self.log = log
        self.offset = 0

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    def _call(self, method: str, data: dict | None = None, files: dict | None = None) -> dict:
        r = self.client.post(API.format(token=self.token, method=method), data=data, files=files)
        r.raise_for_status()
        body = r.json()
        if not body.get("ok"):
            raise RuntimeError(f"Telegram {method} gagal: {body.get('description')}")
        return body.get("result") or {}

    def _safe(self, method: str, data: dict | None = None, files: dict | None = None) -> dict | None:
        if not self.enabled:
            if self.log:
                self.log.info("telegram_disabled", method=method, text=(data or {}).get("text") or (data or {}).get("caption"))
            return None
        try:
            return self._call(method, data, files)
        except Exception as e:  # notifikasi tidak boleh menggagalkan pipeline
            if self.log:
                self.log.warning("telegram_failed", method=method, error=str(e).replace(self.token or "", "***"))
            return None

    def send(self, text: str) -> None:
        self._safe("sendMessage", {"chat_id": self.chat_id, "text": text[:4000]})

    def send_for_approval(self, job_id: str, caption: str, video: Path | None, cover: Path | None) -> None:
        keyboard = json.dumps({"inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": f"approve:{job_id}"},
            {"text": "❌ Reject", "callback_data": f"reject:{job_id}"}]]})
        data = {"chat_id": self.chat_id, "caption": caption[:1000], "reply_markup": keyboard}
        if video and video.exists() and video.stat().st_size <= MAX_VIDEO_BYTES:
            with open(video, "rb") as f:
                if self._safe("sendVideo", data | {"supports_streaming": "true"}, {"video": f}) is not None:
                    return
        if cover and cover.exists():
            with open(cover, "rb") as f:
                if self._safe("sendPhoto", data, {"photo": f}) is not None:
                    return
        self._safe("sendMessage", {"chat_id": self.chat_id, "text": caption, "reply_markup": keyboard})

    def poll_decisions(self) -> list[tuple[str, str]]:
        """Kembalikan [(aksi, job_id)] dari tombol yang ditekan di chat yang diizinkan."""
        if not self.enabled:
            return []
        try:
            updates = self._call("getUpdates", {"offset": self.offset, "timeout": 0,
                                                "allowed_updates": json.dumps(["callback_query"])})
        except Exception as e:
            if self.log:
                self.log.warning("telegram_poll_failed", error=str(e).replace(self.token or "", "***"))
            return []
        out = []
        for u in updates or []:
            self.offset = max(self.offset, u["update_id"] + 1)
            cq = u.get("callback_query")
            if not cq:
                continue
            chat = str(((cq.get("message") or {}).get("chat") or {}).get("id", ""))
            data = cq.get("data", "")
            if chat != self.chat_id or ":" not in data:
                continue
            action, job_id = data.split(":", 1)
            if action in ("approve", "reject"):
                out.append((action, job_id))
                self._safe("answerCallbackQuery", {"callback_query_id": cq["id"],
                                                   "text": "Disetujui" if action == "approve" else "Ditolak"})
        return out
