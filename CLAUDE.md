# CLAUDE.md

Panduan untuk sesi Claude Code berikutnya di repo ini. Rencana & milestone: `PLAN.md`. Pemilik proyek menulis dalam Bahasa Indonesia; komentar kode, pesan log untuk pengguna, dan dokumentasi juga Bahasa Indonesia.

## Perintah penting

```bash
uv sync                                   # pasang dependensi
uv run pytest                             # semua test (API di-mock)
uv run pytest -m "not ffmpeg"             # tanpa test render nyata
uv run python -m studio run --once        # satu video penuh (butuh .env)
uv run python -m studio run --once --config <yaml>   # mis. config dengan provider fake
uv run python -m studio stage <nama> --job <id>
```

Uji end-to-end tanpa internet/API key: salin `config/config.example.yaml`, ganti `provider` LLM menjadi `fake`, `tts.provider: fake`, `visual.provider: placeholder`.

## Arsitektur

- `studio/pipeline.py` — daftar `STAGES` berurutan (idea, script, review, voice, subtitle, visual, render, qc). Tiap tahap: modul di `studio/stages/` dengan `NAME`, `OUTPUT` (file penanda selesai, relatif ke folder job), dan `run(ctx, job, **kw)`. Tahap yang `OUTPUT`-nya sudah ada dilewati; `--force X` mengulang X dan semua tahap sesudahnya.
- Data antar tahap = model pydantic di `studio/models.py`, ditulis sebagai JSON di `data/jobs/<id>/` lewat `Job.write_model` (atomic).
- `studio/context.py` — `Context`: settings, DB, logger, `emit()` event (`job_started`, `job_progress`, `job_done`, `job_failed`, `artifact`), `record_cost()`, `check_budget()`. Pipeline TIDAK boleh tahu soal dashboard/kantor virtual; dashboard hanya membaca tabel `events`.
- `studio/db.py` — SQLite (`events`, `costs`, `topics`, `hooks`). Skema `CREATE IF NOT EXISTS`.
- Provider di belakang interface (Protocol):
  - LLM: `providers/llm/` (anthropic, gemini, openai_compat, cli_agent, fake; provider custom didefinisikan di `config.llm.providers`) — `generate_json(system, prompt, schema, model, effort) -> LLMResult`. Selalu lewat `router.generate(ctx, task, ...)`: mencoba provider utama lalu `fallback` dari config, menunggu saat rate limit (`router.sleep`, di-patch di test), mencatat biaya, mengecek anggaran. Ringkasan biaya: `studio/costs.py`. Model per tugas di `config.llm.tasks`; reviewer sengaja beda model dari penulis.
  - TTS: `providers/tts/` — `synthesize(text, out_wav, voice, rate) -> list[WordTiming]` (kosong = pipeline mengestimasi).
  - Visual: `providers/visual/` — `fetch(query, count, min_duration, exclude, cache_dir) -> list[VisualAsset]` (pexels, placeholder). Gambar clay: `providers/visual/clay.py` `generate(prompt, cache_dir)`; mode `pexels|clay|hybrid` di `stages/visual.py`, dengan batas anggaran bulanan (biaya dicatat provider `clay`).
  - Buat provider lewat `providers/factory.py` / `router._provider`; test menyuntik mock dengan `factory.override(...)` / `router.register(...)`.
- Template gaya: `studio/render/templates/*.yaml` dipilih dari `script.format` (shot_seconds, label, badge nomor listicle, grade, SFX).
- Render: `studio/render/` — `effects.shot_filter` (crop 9:16, Ken Burns, stop motion 12 fps + jitter, grade), `subtitles.py` (ASS karaoke, hook, CTA, watermark, cover; semua posisi di dalam safe zone dari `brand.yaml`), `ffmpeg.py` (wrapper). Render = per shot → concat (`-c copy`) → final (subtitle + logo + narasi + musik dengan sidechain ducking + loudnorm -14 LUFS).

- Operasional: `studio/queue.py` (tabel `jobs`, claim/fail/backoff/recover), `studio/service.py` (worker `process_one`, outbox, `decide` approve/reject, scheduler APScheduler, `cleanup`), `studio/notify.py` (Telegram, polling callback). `NonRetryable` (`studio/errors.py`) untuk kegagalan isi yang tidak perlu diulang.
- Dashboard: `studio/web/` — `office.py` menerjemahkan tabel `events`/`costs`/`jobs` menjadi status karyawan (idle/working/handoff/waiting/error/done), `app.py` FastAPI (API state, detail job, media whitelist, approve/reject, run manual, SSE `/api/events`, basic auth opsional `DASHBOARD_PASSWORD`). Front-end Phaser 3 di `static/office.js` dengan tekstur prosedural (tanpa aset luar); Phaser di-vendor di `static/vendor/` karena CDN bisa diblokir. `serve` menjalankan dashboard di thread uvicorn.
- Publikasi: `studio/publish/` — `youtube.py` (OAuth refresh token + resumable upload via httpx, `containsSyntheticMedia`), `instagram.py` (container REELS resumable → rupload → poll → media_publish), `__init__.py` (`publish_job`/`publish_pending` dari status `approved`, tabel `publications` agar retry tidak menggandakan upload, `refresh_stats` mengisi `hooks.views`). Status akhir `published` atau `publish_failed`. Draft tetap default; upload hanya jika `publish.youtube/instagram: true`.
- TTS: edge, elevenlabs (`/with-timestamps`, timestamp karakter → kata), gemini (arahan gaya di prompt, PCM 24 kHz), espeak (offline), fake. `stages/voice.py` mencoba `tts.chain()` berurutan dan mencatat biaya per karakter (`usd_per_1k_chars`). `factory.tts(name, settings)`.

## Konvensi

- Python 3.11+, type hints, pydantic v2. Jangan menambah dependensi berat tanpa alasan (VPS 4 vCPU tanpa GPU).
- Claude: model default `claude-opus-5-5` via SDK `anthropic`, `client.beta.messages.create` dengan `output_config.format` (JSON schema dari `strict_json_schema`) dan server-side fallback. Opus 5.5 tidak menerima `thinking: disabled`, `budget_tokens`, atau `tool_choice` paksa; atur kedalaman lewat `output_config.effort`.
- Schema yang dikirim ke LLM tidak boleh memakai constraint numerik/panjang (dihapus oleh `strict_json_schema`); validasi tambahan dilakukan di kode (lihat `stages/script.validate`).
- Rahasia hanya dari `.env` lewat `config.secret()`; jangan pernah log atau commit. Logger structlog sudah menyensor nilai key yang dikenal.
- Semua ukuran desain di `brand.yaml` untuk lebar 1080 dan diskalakan (`Layout.px`).
- Setiap modul baru wajib punya test dengan panggilan jaringan di-mock (respx untuk HTTP, objek palsu untuk SDK).
- Satu milestone = satu PR. Jangan merge ke `main` tanpa persetujuan pemilik.
