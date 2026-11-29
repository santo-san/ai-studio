"""State "kantor virtual": menerjemahkan event pipeline menjadi status karyawan.

Pipeline tidak tahu apa-apa soal kantor. Modul ini hanya membaca tabel `events`, `costs`, dan `jobs`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..db import DB

EMPLOYEES: list[dict[str, Any]] = [
    {"id": "idea", "name": "Rina", "role": "Riset Tren & Ide", "color": "#F59F00",
     "desc": "Mencari dan memberi skor ide topik, menjaga agar topik tidak berulang, merotasi kategori."},
    {"id": "script", "name": "Bima", "role": "Penulis Naskah", "color": "#4C6EF5",
     "desc": "Menulis hook 3 detik, isi per adegan, CTA, serta judul/deskripsi/hashtag YouTube & Instagram."},
    {"id": "review", "name": "Sari", "role": "Editor/Reviewer", "color": "#AE3EC9",
     "desc": "Memeriksa fakta, kejelasan, kebijakan platform, kekuatan hook, keterbacaan, dan konsistensi brand."},
    {"id": "voice", "name": "Dimas", "role": "Pengisi Suara", "color": "#12B886",
     "desc": "Merekam narasi (TTS) per adegan beserta timestamp per kata."},
    {"id": "subtitle", "name": "Laras", "role": "Desainer Subtitle", "color": "#E64980",
     "desc": "Menyusun subtitle karaoke, hook di layar, CTA, dan watermark di dalam safe zone."},
    {"id": "visual", "name": "Yoga", "role": "Desainer Visual", "color": "#15AABF",
     "desc": "Memilih stok video atau membuat gambar clay per adegan dan menyusun shot 2-4 detik."},
    {"id": "render", "name": "Tari", "role": "Video Editor", "color": "#FA5252",
     "desc": "Merender video 9:16: efek stop motion, color grade, musik dengan ducking, SFX, cover."},
    {"id": "qc", "name": "Agus", "role": "Quality Control", "color": "#82C91E",
     "desc": "Mengecek durasi, resolusi, codec, loudness, frame hitam, sinkron subtitle, dan cover."},
    {"id": "publish", "name": "Nadia", "role": "Social Media Manager", "color": "#FD7E14",
     "desc": "Menyiapkan outbox, meminta approval, dan (jika diaktifkan) mengunggah ke YouTube & Instagram."},
]
CONSULTANTS: list[dict[str, Any]] = [
    {"id": "consultant_gemini", "name": "Gemini", "role": "Konsultan (Google)", "color": "#5C7CFA", "provider": "gemini",
     "desc": "Dipanggil untuk review naskah, cadangan ide, dan gambar clay."},
    {"id": "consultant_cli", "name": "Copilot & CLI", "role": "Konsultan CLI", "color": "#868E96", "provider": "cli",
     "desc": "CLI agent di VPS (gemini/claude/copilot -p) sebagai cadangan saat API gagal."},
]
STAGE_ORDER = [e["id"] for e in EMPLOYEES]
NEXT_DESK = {a: b for a, b in zip(STAGE_ORDER, STAGE_ORDER[1:])}


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def employee_states(db: DB, recent: int = 400) -> dict[str, dict[str, Any]]:
    """Status terkini tiap karyawan dari event terakhir: idle | working | handoff | error | done."""
    with db.conn() as c:
        rows = c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (recent,)).fetchall()
        costs = c.execute("SELECT stage, provider, model, SUM(usd) usd FROM costs WHERE day=? GROUP BY stage, provider, model",
                          (_today(),)).fetchall()
    events = [dict(r) for r in reversed(rows)]
    import json

    states: dict[str, dict[str, Any]] = {}
    for e in EMPLOYEES + CONSULTANTS:
        states[e["id"]] = {**e, "status": "idle", "job_id": None, "task": "", "progress": 0, "logs": [],
                           "model": None, "cost_today": 0.0, "last_output": None}
    for ev in events:
        data = json.loads(ev["data"] or "{}") if isinstance(ev["data"], str) else (ev["data"] or {})
        st = states.get(ev["stage"] or "")
        t = ev["type"]
        if t == "llm_call":
            prov = data.get("provider", "")
            if st:
                st["model"] = f"{prov}/{data.get('model', '')}"
            key = "consultant_gemini" if prov == "gemini" else ("consultant_cli" if prov.endswith("_cli") else None)
            if key:
                states[key].update(status="done", job_id=ev["job_id"], task=f"Membantu {ev['stage']}")
                states[key]["logs"].append(f"{ev['ts'][11:19]} dipanggil untuk {ev['stage']}")
        if st is None and t in ("job_ready", "job_approved", "job_rejected"):
            st = states["publish"]
        if st is None:
            continue
        line = None
        if t == "job_started":
            st.update(status="working", job_id=ev["job_id"], task=f"Mengerjakan {ev['job_id']}", progress=0)
            line = "mulai"
        elif t == "job_progress":
            st.update(status="working", progress=data.get("pct", 0), task=data.get("message") or st["task"])
            line = data.get("message")
        elif t == "job_done":
            st.update(status="handoff" if ev["stage"] in NEXT_DESK else "done", progress=100, done_ts=ev["ts"],
                      last_output=data.get("output"), task=f"Selesai ({data.get('seconds', '?')} dtk)")
            line = "selesai"
        elif t == "job_failed":
            st.update(status="error", task=data.get("error", "gagal"))
            line = "GAGAL: " + str(data.get("error", ""))[:120]
        elif t == "job_ready":
            st.update(status="waiting", job_id=data.get("job_id") or ev["job_id"], task="Menunggu approval di ruang rapat")
            line = "video masuk outbox"
        elif t in ("job_approved", "job_rejected"):
            st.update(status="done", task="Disetujui" if t == "job_approved" else "Ditolak")
            line = t.replace("job_", "")
        elif t == "artifact":
            st["last_output"] = data.get("kind")
            line = f"hasil: {data.get('preview', '')}"
        elif t == "review_score":
            line = f"skor review {data.get('average')} ({'lolos' if data.get('passed') else 'revisi'})"
        if line:
            st["logs"].append(f"{ev['ts'][11:19]} {line}")
            st["logs"] = st["logs"][-8:]
    for r in costs:
        prov = r["provider"] or ""
        if r["stage"] in states:
            states[r["stage"]]["cost_today"] += r["usd"] or 0
        if prov in ("gemini", "clay"):
            states["consultant_gemini"]["cost_today"] += r["usd"] or 0
    # handoff hanya sesaat: setelah beberapa detik atau jika tahap berikutnya sudah mulai, kembali idle
    now = datetime.now(timezone.utc)
    for sid, nxt in NEXT_DESK.items():
        st = states[sid]
        if st["status"] != "handoff":
            continue
        age = (now - datetime.fromisoformat(st["done_ts"])).total_seconds() if st.get("done_ts") else 999
        if age > 8 or states[nxt]["status"] in ("working", "error"):
            st["status"] = "idle"
    for st in states.values():
        st.pop("done_ts", None)
    return states


def stats(db: DB) -> dict[str, Any]:
    with db.conn() as c:
        def one(sql, *a):
            return c.execute(sql, a).fetchone()[0]
        has_jobs = one("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='jobs'")
        made = one("SELECT COUNT(*) FROM events WHERE type='job_done' AND stage='qc'")
        cost_today = one("SELECT COALESCE(SUM(usd),0) FROM costs WHERE day=?", _today())
        cost_month = one("SELECT COALESCE(SUM(usd),0) FROM costs WHERE day>=?", _today()[:8] + "01")
        uploaded = one("SELECT COUNT(*) FROM jobs WHERE status='published'") if has_jobs else 0
        pending = one("SELECT COUNT(*) FROM jobs WHERE status='awaiting_approval'") if has_jobs else 0
    return {"videos_made": made, "cost_today": round(cost_today, 4), "cost_month": round(cost_month, 4),
            "uploaded": uploaded, "pending_approval": pending}
