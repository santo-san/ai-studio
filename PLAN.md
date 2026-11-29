# PLAN.md — AI Studio

Status: **disetujui** (2026-11-29)

Sistem otomatis pembuat video pendek vertikal (YouTube Shorts & Instagram Reels), 30–60 detik, 1080x1920, berjalan terjadwal di VPS Ubuntu 24.04 (4 vCPU, 8 GB RAM, tanpa GPU).

---

## 1. Keputusan yang sudah diambil

| Topik | Keputusan | Sumber |
|---|---|---|
| Lokasi kode | Repo baru di GitHub milik Santosan (`santo-san/ai-studio`, private) | Jawaban user |
| LLM utama | Claude Opus 5.5 (`claude-opus-5-5`) via Anthropic API key | Jawaban user |
| Anggaran gambar AI | Rp0–200.000 per bulan (≈ $0–12), batas keras di config | Jawaban user |
| Niche | "Fakta Singkat": rotasi 5 kategori (sains, hewan, tubuh manusia, sejarah, teknologi) | Usulan default |
| Bahasa | Bahasa Indonesia santai, bukan bahasa baku | Brief |
| Gaya visual | Claymation/stop motion **orisinal** dengan maskot sendiri (bukan tiruan karakter/studio lain) | Usulan default |
| Brand | Nama channel & logo placeholder dulu, mudah diganti di `config/brand.yaml` | Usulan default |
| Publikasi | Default OFF; mode draft ke `outbox/` + notifikasi Telegram | Brief |

Catatan penting soal "Claude Max": langganan Max tidak bisa dipakai sebagai kredit API. Pipeline memanggil Anthropic API dengan API key yang ditagih per token (estimasi di §7). Adapter opsional `claude -p` (Claude Code CLI login akun Max) disediakan sebagai fallback, bukan jalur utama.

---

## 2. Gaya visual: "Clay Facts"

Stop motion asli tidak bisa dibuat di VPS tanpa GPU, jadi tampilannya disimulasikan:

1. **Gambar AI bergaya claymation** (plasticine, tekstur sidik jari, lighting studio lembut, latar diorama miniatur) dengan **maskot orisinal** sebagai pembawa acara, misalnya karakter tanah liat bulat berwarna aksen brand. Prompt gaya + deskripsi maskot dikunci di config agar konsisten antar video.
2. **Efek stop motion di FFmpeg**: frame rate visual diturunkan ke 12 fps (frame di-hold), sedikit jitter posisi/rotasi per frame, Ken Burns halus, grain tipis. Narasi & subtitle tetap mulus 30 fps.
3. **Hemat gambar**: 1 gambar dipakai untuk 2–3 shot (crop/zoom berbeda), jadi 5–7 gambar cukup untuk 1 video.
4. **Mode gratis (anggaran 0)**: stok video Pexels + filter warna brand + efek 12 fps. Tidak terlihat clay, tapi tetap konsisten. Ini jalur Milestone 1.

Gaya dipilih per video lewat `visual.mode: pexels | clay | hybrid` di config.

---

## 3. Arsitektur

```
           ┌────────────── config.yaml / brand.yaml / .env ──────────────┐
           │                                                             │
 Scheduler ──► Job Queue (SQLite) ──► Pipeline Runner ──► Event Bus ──► Dashboard (FastAPI + SSE)
 (APScheduler)   status per tahap        │                 (job_started,       └─ Kantor virtual (Phaser)
                 retry + backoff         │                  job_progress,
                 resume setelah restart  │                  job_done, job_failed)
                                         ▼
  1 Ide → 2 Naskah → 3 Review → 4 Suara → 5 Subtitle → 6 Visual → 7 Render → 8 QC → 9 Publikasi
     │        │          │          │          │           │          │        │         │
     └────────┴──────────┴── LLMRouter / TTSProvider / VisualProvider / Publisher (interface) ──┘
```

Prinsip:
- **Tiap tahap = modul terpisah** dengan `run(job_dir) -> StageResult`. Input/output berupa file JSON + aset di `data/jobs/<job_id>/`. Tahap yang outputnya sudah ada dilewati kecuali `--force`.
- **Bisa dijalankan sendiri**: `python -m studio stage script --job <id>`.
- **Pipeline tidak tahu soal kantor virtual.** Ia hanya memancarkan event; dashboard menerjemahkannya jadi animasi.
- **Biaya dicatat per panggilan** (token, gambar, karakter TTS) ke SQLite; run berhenti jika melewati anggaran harian.

### Isi folder per video
```
data/jobs/2026-11-30_001/
  idea.json        # topik, kategori, skor, alasan
  script.json      # hook, adegan[], CTA, judul, deskripsi, hashtag (YT & IG)
  review.json      # skor fakta/kejelasan/kebijakan/hook/keterbacaan/brand + catatan
  audio/narration.mp3, words.json   # timestamp per kata
  subs/subtitles.ass
  visuals/scene_01.jpg|mp4 ...
  render/final.mp4, cover.jpg
  qc.json
  publish.json
```

---

## 4. Struktur folder repo

```
ai-studio/
  studio/
    __main__.py          # CLI (typer): run --once, stage, serve, schedule
    config.py            # load & validasi config (pydantic)
    models.py            # skema JSON tiap tahap (pydantic)
    events.py            # event bus (in-process + tabel events SQLite)
    queue.py             # antrian job SQLite, retry/backoff, resume
    costs.py             # pencatatan biaya & batas anggaran
    pipeline.py          # urutan tahap, skip jika output ada
    stages/
      idea.py script.py review.py voice.py subtitle.py visual.py render.py qc.py publish.py
    providers/
      llm/       base.py anthropic.py gemini.py openai_compat.py cli_agent.py router.py
      tts/       base.py edge.py elevenlabs.py gemini.py
      visual/    base.py pexels.py pixabay.py gemini_image.py (Imagen/Gemini) video_ai.py (stub)
      publish/   base.py youtube.py instagram.py telegram.py
      trends/    google_trends.py rss.py reddit.py
    render/
      ffmpeg.py          # builder filtergraph
      effects.py         # ken burns, stop-motion 12fps + jitter, transisi
      subtitles.py       # ASS karaoke, highlight kata kunci, safe zone
      templates/         # fakta_cepat.yaml, listicle.yaml, storytelling.yaml
    web/
      app.py             # FastAPI: API antrian, approve/reject, SSE
      static/office/     # Phaser: kantor virtual pixel art
      templates/
  config/
    config.example.yaml
    brand.yaml           # palet, font, gaya subtitle, logo, intro/outro, prompt gaya clay, maskot
    prompts/             # prompt tiap tahap (bisa diedit tanpa ubah kode)
  assets/
    fonts/ music/ sfx/ brand/ office/   # + ATTRIBUTION.md
  tests/                 # pytest, semua API di-mock
  docker/Dockerfile
  docker-compose.yml
  .env.example
  PLAN.md README.md CLAUDE.md
  pyproject.toml         # dikelola uv
```

---

## 5. Pilihan library & alasannya

| Kebutuhan | Pilihan | Alasan |
|---|---|---|
| Bahasa/env | Python 3.12 + **uv** | Cepat, lockfile reproducible, cocok di Docker |
| CLI | **typer** | Rapi, auto help |
| Config & skema | **pydantic v2** + PyYAML | Validasi config dan JSON antar tahap |
| LLM Claude | **anthropic** SDK resmi | Opus 5.5, structured output, caching prompt |
| LLM Gemini | **google-genai** | Gemini Flash (murah) + Imagen/Gemini image + Gemini TTS |
| OpenAI-compatible | **openai** SDK dengan base_url | Satu adapter untuk OpenRouter/Groq/dll. |
| TTS gratis | **edge-tts** | Suara id-ID (Ardi/Gadis) gratis, memberi word boundary |
| TTS berbayar | ElevenLabs REST, Gemini TTS | Opsi kualitas lebih tinggi |
| Timestamp kata | Word boundary edge-tts; fallback **faster-whisper** (model small, int8, CPU) | Whisper hanya dipakai jika TTS tidak memberi timestamp |
| Stok visual | Pexels API (+ Pixabay cadangan) via **httpx** | Gratis, lisensi bebas pakai |
| Render | **FFmpeg** langsung (filtergraph dibangun di Python) | Paling cepat di CPU, kontrol penuh; MoviePy terlalu lambat untuk 1080x1920, Remotion butuh Chrome+Node yang berat untuk 4 vCPU |
| Subtitle | Format **ASS** (libass di FFmpeg) | Karaoke per kata, outline, warna aksen, posisi safe zone |
| Analisis audio QC | ffprobe + filter `ebur128`/`volumedetect` | Cek kosong/clipping tanpa dependensi tambahan |
| Antrian & data | **SQLite** (sqlite3/SQLModel) | Cukup untuk 1–2 video/hari, tanpa server DB |
| Scheduler | **APScheduler** di dalam service | Jadwal di config.yaml, satu container |
| Retry | **tenacity** | Backoff eksponensial untuk panggilan API |
| Logging | **structlog** (JSON) dengan filter rahasia | Terstruktur, API key tidak pernah ter-log |
| Web | **FastAPI** + Jinja2 + **SSE** | Ringan; SSE cukup untuk update satu arah |
| Kantor virtual | **Phaser 3** (dari CDN, tanpa build step) | Tilemap, sprite animation, klik objek; jalan di HP |
| Aset pixel art | Kenney (CC0) + placeholder buatan sendiri | Lisensi aman, atribusi dicatat |
| Font | Google Fonts: **Poppins** ExtraBold (judul) + Bold (subtitle) | OFL, terbaca di layar HP; satu keluarga font yang statis lebih konsisten di libass daripada font variabel Inter |
| Musik | YouTube Audio Library / Pixabay Music (disimpan lokal) | Bebas royalti, dicatat di ATTRIBUTION.md |
| Upload | google-api-python-client (YouTube Data API v3), Instagram Graph API via httpx | API resmi |
| Notifikasi | Telegram Bot API via httpx | Approve/reject dengan tombol inline |
| Test | **pytest** + respx (mock HTTP) | Semua API di-mock |

Referensi desain (dibaca, bukan disalin): MoneyPrinterTurbo (MIT), ShortGPT (MIT), short-video-maker (MIT). Kode ditulis sendiri.

---

## 6. Desain kreatif (DKV)

- **Brand kit** di `config/brand.yaml`: 1 warna utama, 1 aksen (highlight kata kunci), netral gelap/terang; Poppins ExtraBold untuk hook/cover, Poppins Bold untuk subtitle; watermark logo kecil di kiri atas (di dalam safe zone); intro 0,5 dtk (sting logo) dan outro 1,5 dtk (CTA + maskot).
- **Safe zone 9:16**: teks penting hanya di area y 10%–80% dan x 6%–84% (sisi kanan dikosongkan untuk tombol like/comment). Subtitle di sekitar 62–72% tinggi layar.
- **Subtitle**: 3–5 kata per baris, maks 2 baris, kata aktif membesar 110% + warna aksen, outline tebal + bayangan agar kontras di atas visual apa pun.
- **Ritme**: hook teks besar di 0–2 dtk (tanpa intro panjang), ganti shot tiap 2–4 dtk, zoom/pan halus, SFX "pop"/"whoosh" ringan saat angka/kata kunci muncul, musik di-duck (sidechain) ~ -18 dB saat narasi.
- **Template** (dipilih otomatis dari `script.json.format`):
  - `fakta_cepat`: 1 fakta, hook → penjelasan → "plot twist" → CTA.
  - `listicle`: 3–5 poin bernomor, angka besar di layar.
  - `storytelling`: narasi singkat dengan ketegangan, cocok untuk sejarah.
- **Cover**: 2–5 kata besar, satu fokus visual (maskot atau objek utama), dirender dari frame terbaik + overlay teks.
- **Hook**: penulis membuat 3 variasi hook; reviewer memilih terbaik. Variasi dan performanya (views/retention jika upload aktif) disimpan di tabel `hooks` untuk dipakai sebagai contoh di prompt berikutnya.
- **Reviewer** menilai 6 aspek (0–10): akurasi fakta, kejelasan, kepatuhan kebijakan platform, kekuatan hook, keterbacaan teks layar, konsistensi brand. Ambang default 7,5 rata-rata dan tidak ada aspek di bawah 6; maks 2 revisi otomatis.

---

## 7. Estimasi biaya per video

Asumsi kurs ≈ Rp16.500/USD. Harga per token/gambar diambil dari daftar harga saat ini dan akan dicek ulang saat implementasi; semuanya tercatat otomatis di dashboard.

| Item | Rincian | Per video |
|---|---|---|
| Ide (Opus 5.5) | ~2k input + ~1,5k output (termasuk thinking), $4/$20 per 1M token | ≈ $0,04 |
| Naskah (Opus 5.5) | ~4k input + ~4k output | ≈ $0,10 |
| Review (Gemini Flash, model berbeda dari penulis) | ~3k token, kadang tier gratis | ≈ $0,00–0,01 |
| Revisi (rata-rata 0,5×) | | ≈ $0,05 |
| TTS edge-tts | gratis | $0 |
| Stok Pexels | gratis | $0 |
| Gambar clay (mode `clay`) | 6 gambar × ~$0,02–0,04 | ≈ $0,12–0,24 |
| Render/QC | CPU VPS sendiri | $0 |
| **Total mode gratis (Pexels)** | | **≈ $0,20 ≈ Rp3.300** |
| **Total mode clay** | | **≈ $0,35–0,45 ≈ Rp6.000–7.500** |

Per bulan pada 1–2 video/hari (30–60 video):
- LLM (Opus 5.5): ≈ $6–12 (Rp100–200 rb)
- Gambar clay: dibatasi `budget.images_monthly_idr: 200000`. Jika batas tercapai, otomatis turun ke mode Pexels.
- Rem tambahan: `budget.daily_usd` untuk semua API.

Penghematan opsional (tidak diaktifkan tanpa persetujuan): ide memakai Gemini Flash, prompt caching untuk system prompt panjang.

---

## 8. Milestone

**M1 — Satu video lokal, gratis** (`python -m studio run --once`)
Ide + naskah dengan Opus 5.5 → edge-tts → subtitle karaoke (word boundary) → Pexels → render FFmpeg dengan brand kit, safe zone, efek 12 fps → QC dasar → `data/jobs/<id>/render/final.mp4` + cover. Termasuk test (mock), Dockerfile, `.env.example`, README awal, CLAUDE.md.

**M2 — Kualitas**: tahap review + revisi otomatis, 3 template gaya, variasi hook, QC lengkap (sinkron subtitle, loudness, clipping).

**M3 — Multi-AI router**: LLMRouter per tugas (Claude/Gemini/OpenAI-compatible/CLI agent), fallback saat gagal/rate limit, pencatatan biaya, batas anggaran harian.

**M4 — Gaya clay**: provider gambar Gemini/Imagen, maskot konsisten, batas anggaran gambar bulanan.

**M5 — Operasional**: antrian SQLite dengan retry & resume, APScheduler, notifikasi Telegram, ringkasan biaya harian, pembersihan aset lama, Docker Compose penuh.

**M6 — Dashboard kantor virtual**: FastAPI + SSE + Phaser; 8 karyawan + konsultan Gemini, animasi sesuai status, ruang rapat untuk approval, papan jadwal & statistik, preview hasil, mobile friendly.

**M7 — Publikasi**: YouTube Data API v3 (OAuth) dan Instagram Graph API (Reels), mode draft default, label konten AI sesuai kebijakan platform.

Tiap milestone dikirim sebagai PR terpisah ke `santo-san/ai-studio`.

---

## 9. Yang dibutuhkan dari Santosan

1. **Buat repo kosong** `ai-studio` di GitHub (private, tanpa README), dan pastikan Claude GitHub App punya akses ke repo itu.
2. API key di `.env` VPS (tidak pernah dikirim ke saya): `ANTHROPIC_API_KEY`, `PEXELS_API_KEY`; nanti `GEMINI_API_KEY`, `ELEVENLABS_API_KEY`, token Telegram.
3. Nanti (M7): akun YouTube dan Instagram Business/Creator.

## 10. Risiko

- Fakta salah → reviewer + instruksi "hanya fakta yang umum terverifikasi", dan mode draft default sehingga ada approval manusia.
- Konsistensi maskot di gambar AI tidak sempurna → prompt gaya dikunci + gambar referensi maskot (jika model mendukung) + reviewer brand.
- Kebijakan konten AI/reused content YouTube → narasi orisinal, visual diolah, label AI.
- Render di 4 vCPU: target < 5 menit per video 60 dtk (preset `veryfast`, CRF 20).
