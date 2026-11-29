# AI Studio

Pipeline otomatis yang membuat video pendek vertikal (YouTube Shorts & Instagram Reels) dari ide sampai MP4 siap upload: ide → naskah → review → suara → subtitle → visual → render → QC.

Status: **M1–M7 selesai** — pipeline lengkap, review kualitas, multi-AI, gambar clay, antrian + jadwal + Telegram, dashboard kantor virtual, upload YouTube/Instagram (draft default), suara ElevenLabs/Gemini. Rencana di [PLAN.md](PLAN.md).

**Mulai dari sini: [docs/PANDUAN.md](docs/PANDUAN.md)** — langkah demi langkah, termasuk membuat video contoh langsung dari tab GitHub Actions tanpa VPS.

```bash
python -m studio run --once
# -> data/jobs/<job_id>/render/final.mp4 dan cover.jpg
```

---

## 1. Setup VPS dari nol (Ubuntu 24.04)

### Opsi A — Docker (disarankan)

```bash
# 1. Pasang Docker
sudo apt update && sudo apt install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && newgrp docker

# 2. Ambil kode
git clone https://github.com/santo-san/ai-studio.git
cd ai-studio

# 3. Isi rahasia & config
cp .env.example .env && nano .env            # isi ANTHROPIC_API_KEY dan PEXELS_API_KEY
cp config/config.example.yaml config/config.yaml   # opsional, untuk diubah

# 4. Bangun image & buat satu video
docker compose build
docker compose run --rm studio run --once
ls data/jobs/*/render/
```

### Opsi B — Tanpa Docker

```bash
sudo apt update && sudo apt install -y ffmpeg git
curl -LsSf https://astral.sh/uv/install.sh | sh && source ~/.bashrc
git clone https://github.com/santo-san/ai-studio.git && cd ai-studio
uv sync
cp .env.example .env && nano .env
uv run python -m studio run --once
```

Spesifikasi yang diuji: 4 vCPU, 8 GB RAM, tanpa GPU. Render satu video 45 detik butuh sekitar 1–2 menit.

---

## 2. Cara mendapatkan API key

| Key | Wajib? | Cara mendapatkan |
|---|---|---|
| `ANTHROPIC_API_KEY` | Ya (M1) | Daftar di [console.anthropic.com](https://console.anthropic.com), isi saldo di **Billing**, lalu **API Keys → Create Key**. Catatan: langganan Claude Max/Pro **tidak** berlaku untuk API; API ditagih per token terpisah. Pasang batas belanja bulanan di Console. |
| `PEXELS_API_KEY` | Ya (M1) | Daftar gratis di [pexels.com/api](https://www.pexels.com/api/), klik **Your API Key**. Batas default 200 request/jam. |
| `GEMINI_API_KEY` | Disarankan (M2) | Dipakai reviewer naskah: [aistudio.google.com](https://aistudio.google.com) → **Get API key**. Tanpa key ini, review memakai Claude. |

| `ELEVENLABS_API_KEY` | Opsional | [elevenlabs.io](https://elevenlabs.io) → Profile → API Keys. |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Disarankan (M5) | Lihat bagian Telegram di bawah. |
| `YOUTUBE_*`, `INSTAGRAM_*` | Opsional (M7) | Hanya untuk upload otomatis. Lihat bagian "Upload ke YouTube & Instagram". |

Tanpa `PEXELS_API_KEY`, pipeline tetap jalan memakai visual gradien warna brand (placeholder) dan memberi peringatan di log.

---

## 3. Menjalankan

```bash
python -m studio run --once                        # ide otomatis
python -m studio run --once --topic "Kenapa langit biru"
python -m studio jobs                              # daftar job & tahap yang selesai
python -m studio run --once --job 20261130-080000  # lanjutkan job yang gagal di tengah
python -m studio run --once --job <id> --force subtitle   # ulang subtitle dan tahap sesudahnya
python -m studio stage render --job <id>           # ulang satu tahap saja
```

Tiap video punya folder sendiri:

```
data/jobs/<job_id>/
  idea.json  script.json
  audio/narration.wav  audio/voice.json   # timestamp per kata
  subs/subtitles.ass
  visuals/plan.json                       # shot, sumber, kredit
  render/final.mp4  render/cover.jpg
  qc.json
```

Biaya tiap panggilan API dicatat di `data/studio.db` (tabel `costs`). Run berhenti otomatis jika melewati `budget.daily_usd`.

### Mengubah tampilan

- `config/brand.yaml`: nama channel, warna, font, ukuran subtitle, safe zone, teks CTA, watermark. Taruh logo PNG transparan di `assets/brand/logo.png` untuk mengganti watermark teks.
- `config/prompts/*.md`: gaya bahasa dan aturan naskah. Bisa diedit tanpa menyentuh kode.
- `assets/music/`: taruh mp3 bebas royalti; satu dipilih per video dan volumenya otomatis turun saat narasi.

### Mode terjadwal (VPS)

```bash
docker compose up -d          # jalan terus, restart otomatis
docker compose logs -f        # log JSON terstruktur
docker compose exec studio python -m studio queue      # lihat antrian
docker compose exec studio python -m studio enqueue --topic "..."   # tambah job manual
docker compose exec studio python -m studio approve <job_id>
```

- Jadwal di `config.yaml` → `schedule.times` (default 07:00 dan 17:00 WIB, maks 2 video/hari).
- Antrian SQLite: error sementara diulang otomatis (5, 10, 20 menit); job yang terputus saat VPS restart dilanjutkan dari tahap terakhir. Naskah gagal review atau QC gagal tidak diulang dan langsung dilaporkan.
- Video yang lolos masuk `outbox/<job_id>/` (video.mp4, cover.jpg, caption.txt untuk YouTube & Instagram, metadata.json) dan dikirim ke Telegram dengan tombol **Approve/Reject**.
- Ringkasan biaya harian dikirim ke Telegram pukul 21:00; aset lama dihapus otomatis pukul 03:30 (`retention`).

**Telegram**: buat bot di [@BotFather](https://t.me/BotFather) (`/newbot`) → isi `TELEGRAM_BOT_TOKEN`. Kirim pesan apa saja ke bot, lalu buka `https://api.telegram.org/bot<TOKEN>/getUpdates` dan salin `chat.id` ke `TELEGRAM_CHAT_ID`. Hanya chat ini yang bisa approve.

### Dashboard kantor virtual

`serve` (dan `docker compose up`) sekaligus menjalankan dashboard di port 8000. Port hanya dibuka ke `127.0.0.1`, jadi buka dari laptop lewat SSH tunnel:

```bash
ssh -L 8000:localhost:8000 user@ip-vps     # lalu buka http://localhost:8000
```

Isi kantor: 9 karyawan pixel art (Rina riset ide, Bima naskah, Sari editor, Dimas suara, Laras subtitle, Yoga visual, Tari editor video, Agus QC, Nadia social media) plus pojok konsultan (Gemini, CLI agent). Status bergerak real time lewat SSE: mengetik saat bekerja, berjalan membawa berkas ke meja berikutnya, tanda **!** saat error, dan Nadia membawa video ke ruang rapat saat menunggu approval.

- Klik karyawan: tugas, model AI, biaya hari ini, log terbaru.
- Klik monitor: preview hasil (naskah, audio, video, cover).
- Klik meja rapat: approve/reject video. Klik papan tulis: jadwal & antrian.
- Kolom "Topik" + **Buat video** menambah job manual.

Jika dashboard ingin dibuka tanpa tunnel, isi `DASHBOARD_PASSWORD` di `.env` (login basic auth, username bebas) dan pasang di belakang reverse proxy HTTPS. `serve --port 0` mematikan dashboard; `python -m studio web` menjalankan dashboard saja.

### Upload ke YouTube & Instagram

Default tetap **draft**: video masuk outbox dan menunggu approve. Upload hanya terjadi jika `publish.youtube` / `publish.instagram` di `config.yaml` bernilai `true`:

- `mode: draft` → setelah Anda tekan **Approve** (Telegram/dashboard/CLI), worker mengunggah ke platform yang aktif.
- `mode: auto` → tanpa approval, video yang lolos QC langsung diunggah. Pakai hanya setelah yakin dengan kualitasnya.

Error sementara diulang 3x (15, 30 menit); platform yang sudah berhasil tidak diunggah ulang. Upload manual/ulang: `python -m studio publish <job_id>`. Views diambil tiap pagi (`publish.stats_refresh`) dan dipakai untuk memilih contoh hook terbaik di naskah berikutnya; lihat dengan `python -m studio stats`.

**YouTube** (gratis, kuota 10.000 unit/hari, satu upload ~1.600 unit):
1. [console.cloud.google.com](https://console.cloud.google.com) → buat project → **APIs & Services → Library** → aktifkan **YouTube Data API v3**.
2. **OAuth consent screen**: tipe External, tambahkan email Anda sebagai *test user*, lalu **Publish app** (status "In production") agar refresh token tidak kedaluwarsa tiap 7 hari.
3. **Credentials → Create credentials → OAuth client ID** → tipe *Desktop app*. Salin client ID & secret ke `YOUTUBE_CLIENT_ID` / `YOUTUBE_CLIENT_SECRET`.
4. Jalankan `python -m studio youtube-auth`, buka URL yang muncul, izinkan, tempel URL hasil redirect. Salin `YOUTUBE_REFRESH_TOKEN` ke `.env`.
5. Catatan: video dari project API yang belum diaudit Google bisa terkunci *private*. Ajukan [audit API](https://support.google.com/youtube/contact/yt_api_form) jika itu terjadi.

Label AI: setiap upload dikirim dengan `containsSyntheticMedia=true` (label "konten sintetis/diubah" di YouTube) dan kalimat `publish.ai_disclosure` di deskripsi.

**Instagram Reels** (butuh akun Instagram **Business/Creator**):
1. Hubungkan akun Instagram ke Facebook Page, buat app di [developers.facebook.com](https://developers.facebook.com) (tipe Business) dengan produk *Instagram*.
2. Buat token dengan izin `instagram_basic`, `instagram_content_publish`, `instagram_manage_insights`, `pages_read_engagement`. Paling awet: **System User token** di Business Settings (tidak kedaluwarsa). Token user biasa berlaku 60 hari.
3. Isi `INSTAGRAM_ACCESS_TOKEN` dan `INSTAGRAM_USER_ID` (ID akun IG Business, dari `GET /me/accounts?fields=instagram_business_account`).
4. Jika token dari "Instagram Login" (bukan Facebook Login), set `publish.instagram_api_host: graph.instagram.com`.

API Instagram belum punya tombol label "AI info", jadi pengungkapan AI ditulis di caption. Batas API: 50 posting per 24 jam.

### Suara narasi (gaya YouTuber heboh)

| Provider | Kesan | Biaya | Key |
|---|---|---|---|
| `elevenlabs` | Paling hidup & ekspresif, cocok gaya dubbing YouTube hiburan | Starter $5/bln ≈ 30rb karakter ≈ 40 video | `ELEVENLABS_API_KEY` |
| `gemini` | Bisa diarahkan lewat kalimat ("heboh, cepat, dramatis") | sangat murah | `GEMINI_API_KEY` |
| `edge` | Natural tapi datar | gratis | - |

Langkah memilih suara ElevenLabs:
1. elevenlabs.io → **Voices → Voice Library**, filter *Language: Indonesian*, cari "energetic", "narrator", "YouTube". Dengarkan, klik **Add to my voices**, salin **Voice ID**.
2. Coba tanpa membuat video: `python -m studio voice-sample --provider elevenlabs --voice <VOICE_ID>` → `voice_sample.wav`.
3. Isi `tts.provider: elevenlabs`, `tts.elevenlabs.voice_id`, dan `tts.fallback: [gemini, edge, espeak]`. Lebih heboh: turunkan `stability` (0.2–0.3), naikkan `style` (0.6–0.8), `speed` 1.1–1.2.

Naskah juga ditulis dengan gaya energik (`channel.narration_style`) dan suara diproses agar padat & lantang (`render.voice_fx`). Catatan: jangan mengkloning suara pengisi suara tertentu tanpa izinnya; pilih suara dari library atau buat suara sendiri (Voice Design).

### Suara cadangan offline

Jika edge-tts gagal (jaringan/layanan), pipeline otomatis memakai `tts.fallback: espeak` (espeak-ng + suara MBROLA Indonesia; sudah ada di image Docker, atau `sudo apt install espeak-ng mbrola mbrola-id1`). Kualitasnya lebih kaku, tetapi jadwal tetap jalan.

### Kualitas & gaya

- **Review**: setelah naskah ditulis, reviewer menilai 6 aspek (fakta, kejelasan, kebijakan platform, hook, keterbacaan, konsistensi brand). Di bawah ambang (`review.threshold_avg`, `threshold_min`) naskah direvisi otomatis maksimal 2 kali; jika tetap gagal, run berhenti (`review.on_fail: stop`) dan alasannya ada di `review_failed.json`.
- **Template** dipilih otomatis dari format naskah: `fakta_cepat` (potongan 2,6 dtk), `listicle` (angka besar tiap poin), `storytelling` (ritme lebih tenang). Ubah di `studio/render/templates/*.yaml`.
- **Variasi hook** disimpan di tabel `hooks`; hook terbaik dipakai sebagai contoh untuk naskah berikutnya.
- **Sound effect**: whoosh saat ganti adegan dan pop saat kata kunci muncul (dibuat otomatis; ganti dengan `assets/sfx/whoosh.wav` / `pop.wav` milikmu).
- **Timestamp kata**: dari edge-tts. Untuk provider TTS tanpa timestamp, pasang faster-whisper: `uv sync --extra whisper`.
- **QC** juga mengecek loudness (-14 LUFS ±2) dan frame hitam.

### Gaya clay (stop motion)

Atur `visual.mode` di config:

- `pexels` (default, gratis): stok video asli + efek stop motion 12 fps.
- `hybrid`: adegan hook dan penutup memakai gambar claymation AI dengan maskot, sisanya Pexels. Biaya sekitar 2 gambar per video.
- `clay`: semua adegan memakai gambar claymation (maks `max_images_per_video`, satu gambar dipakai untuk 2-3 shot dengan gerak kamera berbeda).

Gambar dibuat dengan Imagen/Gemini (`GEMINI_API_KEY`), di-cache, dan dibatasi `visual.clay.monthly_budget_idr` (default Rp200.000/bulan). Jika anggaran habis atau pembuatan gambar gagal, adegan itu otomatis memakai Pexels.

Maskot orisinal ("Kilo") dideskripsikan di `config/brand.yaml` (`clay_style`). Buat gambar referensi maskot sekali dengan `python -m studio mascot`, periksa hasilnya di `assets/brand/mascot.png`, dan ulangi jika kurang pas. Referensi ini dipakai model gambar Gemini agar maskot konsisten.

### Kolaborasi multi-AI

Tiap tugas (`idea`, `script`, `review`) memilih provider dan model di `config.llm.tasks`, dengan daftar `fallback` yang dicoba berurutan jika provider gagal. Rate limit (429/overloaded) ditunggu dulu 5 dan 10 detik sebelum pindah ke fallback.

Provider yang tersedia: `anthropic`, `gemini`, `openai`, provider OpenAI-compatible apa pun (`type: openai_compat`, mis. OpenRouter/Groq), dan CLI agent yang terpasang di VPS (`type: cli`, mis. `gemini -p`, `claude -p`, `copilot -p`). CLI agent tidak dikenai biaya API, tapi kena batas langganannya masing-masing.

```bash
python -m studio costs --days 7    # ringkasan biaya per hari/provider/model
```

### Test

```bash
uv run pytest            # semua API di-mock; test render nyata butuh ffmpeg
uv run pytest -m "not ffmpeg"   # lewati test render
```

---

## 4. Roadmap

M1 video lokal ✓ · M2 review kualitas & template ✓ · M3 multi-AI router ✓ · M4 gaya clay ✓ · M5 scheduler, antrian, Telegram ✓ · M6 dashboard kantor virtual ✓ · M7 upload YouTube/Instagram ✓. Detail di [PLAN.md](PLAN.md).

Atribusi aset: [ATTRIBUTION.md](ATTRIBUTION.md).
