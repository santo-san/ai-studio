# Panduan langkah demi langkah

Dua jalur: **A** untuk melihat hasil dulu tanpa server (GitHub Actions), **B** untuk menjalankan studio otomatis setiap hari di VPS. Detail teknis ada di [README](../README.md).

---

## A. Coba dulu di GitHub (tanpa VPS, ±10 menit)

GitHub menjalankan pipeline di server mereka dan memberi Anda file video. Tidak ada upload ke YouTube/Instagram.

1. **Masukkan key sebagai Secret.** Di repo GitHub: **Settings → Secrets and variables → Actions → New repository secret**. Isi satu per satu (nama harus persis):

   | Nama secret | Wajib? | Fungsi |
   |---|---|---|
   | `ANTHROPIC_API_KEY` | Wajib | Claude Opus 5.5 menulis ide & naskah |
   | `PEXELS_API_KEY` | Disarankan | Stok video. Tanpa ini visual hanya gradien warna |
   | `GEMINI_API_KEY` | Disarankan | Reviewer naskah & gambar clay |
   | `ELEVENLABS_API_KEY` | Opsional | Suara ekspresif (Riri Rida, dll.) |

   Secret tidak pernah tampil di log dan tidak bisa dibaca orang lain.
2. **Jalankan.** Tab **Actions → Buat video contoh → Run workflow**. Isi:
   - *Topik*: kosongkan agar AI memilih sendiri, atau tulis mis. "Kenapa langit berwarna biru".
   - *Suara*: `edge` (gratis), `elevenlabs`, atau `gemini`.
   - *Voice ID*: untuk ElevenLabs, salin dari elevenlabs.io → Voices → klik suara (mis. Riri Rida) → **ID**.
   - *Visual*: `pexels` (stok video), `hybrid` (pembuka & penutup gambar clay), `clay` (semua gambar clay, pakai anggaran gambar).
3. **Tunggu 5–10 menit** sampai tanda centang hijau.
4. **Unduh hasil.** Klik run tersebut → bagian **Artifacts** → `video-contoh`. Isinya: `video.mp4`, `cover.jpg`, `caption.txt` (judul, deskripsi, hashtag), `script.json`, laporan QC, dan `biaya.txt`.

Biaya per video kira-kira: Claude $0,05–0,15, ElevenLabs ±700 karakter, gambar clay $0,02/gambar. GitHub Actions gratis 2.000 menit/bulan untuk repo private.

---

## B. Pasang di VPS (jalan otomatis 2 video/hari)

### 1. Siapkan server (sekali, ±15 menit)
```bash
ssh user@IP-VPS
sudo apt update && sudo apt install -y git docker.io docker-compose-v2
sudo usermod -aG docker $USER && newgrp docker
git clone https://github.com/santo-san/ai-studio.git && cd ai-studio
```

### 2. Isi key
```bash
cp .env.example .env
nano .env          # isi ANTHROPIC_API_KEY, PEXELS_API_KEY, GEMINI_API_KEY, ELEVENLABS_API_KEY, TELEGRAM_*
cp config/config.example.yaml config/config.yaml
nano config/config.yaml
```
Di `config.yaml` yang biasanya diubah:
- `tts.provider: elevenlabs` dan `tts.elevenlabs.voice_id: "<VOICE_ID>"`
- `schedule.times: ["07:00", "17:00"]` (jam membuat video, WIB)
- `visual.mode: hybrid` jika ingin gambar clay
- Nama channel & warna di `config/brand.yaml`

### 3. Tes satu video
```bash
docker compose build
docker compose run --rm studio python -m studio voice-sample   # dengar suara dulu
docker compose run --rm studio python -m studio run --once     # satu video penuh
```
Hasil ada di `data/jobs/<id>/render/final.mp4`. Salin ke laptop: `scp user@IP-VPS:ai-studio/data/jobs/<id>/render/final.mp4 .`

### 4. Telegram untuk approve (disarankan)
1. Chat [@BotFather](https://t.me/BotFather) → `/newbot` → salin token ke `TELEGRAM_BOT_TOKEN`.
2. Kirim pesan apa saja ke bot Anda, buka `https://api.telegram.org/bot<TOKEN>/getUpdates`, salin angka `chat.id` ke `TELEGRAM_CHAT_ID`.

### 5. Nyalakan mode otomatis
```bash
docker compose up -d
docker compose logs -f
```
Setiap jadwal, studio membuat video → mengirimnya ke Telegram dengan tombol **Approve/Reject** → file siap upload ada di `outbox/<id>/`.

### 6. Buka kantor virtual
Dari laptop: `ssh -L 8000:localhost:8000 user@IP-VPS`, lalu buka http://localhost:8000.

### 7. (Nanti) Upload otomatis
Setelah puas dengan kualitas beberapa video, ikuti bagian "Upload ke YouTube & Instagram" di README, lalu set `publish.youtube: true` / `publish.instagram: true`. Video tetap menunggu Approve kecuali `publish.mode: auto`.

---

## Perintah sehari-hari

| Perlu apa | Perintah (awali dengan `docker compose exec studio`) |
|---|---|
| Lihat antrian | `python -m studio queue` |
| Buat video sekarang | `python -m studio enqueue --topic "..."` |
| Approve / tolak | `python -m studio approve <id>` / `reject <id>` |
| Ganti suara video yang sudah jadi | `python -m studio run --once --job <id> --force voice` |
| Biaya 7 hari | `python -m studio costs` |
| Views video terunggah | `python -m studio stats --refresh` |
