"""CLI AI Studio.

    python -m studio run --once                 # satu video lengkap
    python -m studio run --once --topic "..."   # topik manual
    python -m studio stage render --job <id>    # jalankan/ulang satu tahap
    python -m studio jobs                        # daftar job
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from .config import load_settings
from .context import Context, configure_logging
from .jobs import Job
from .pipeline import STAGE_NAMES, get_stage, run_job, run_stage

app = typer.Typer(add_completion=False, help="AI Studio: pipeline video pendek otomatis")


def _ctx(config: Optional[Path], json_logs: bool) -> Context:
    configure_logging(json_logs=json_logs)
    return Context.create(load_settings(config))


@app.command()
def run(
    once: bool = typer.Option(False, "--once", help="Buat satu video lalu selesai"),
    topic: Optional[str] = typer.Option(None, help="Lewati tahap ide dan pakai topik ini"),
    job_id: Optional[str] = typer.Option(None, "--job", help="Lanjutkan job yang sudah ada"),
    force: list[str] = typer.Option([], help=f"Paksa ulang tahap (dan sesudahnya): {', '.join(STAGE_NAMES)}"),
    config: Optional[Path] = typer.Option(None, help="Path config.yaml"),
    json_logs: bool = typer.Option(False, help="Log dalam format JSON"),
) -> None:
    """Jalankan pipeline sekali. Untuk mode terjadwal pakai `serve`."""
    if not once:
        typer.echo("Pakai --once untuk satu video, atau `python -m studio serve` untuk mode terjadwal.", err=True)
        raise typer.Exit(2)
    ctx = _ctx(config, json_logs)
    jobs_dir = ctx.settings.jobs_dir
    job = Job.open(jobs_dir, job_id) if job_id else Job.create(jobs_dir)
    try:
        run_job(ctx, job, force=set(force), topic=topic)
    except Exception as e:
        typer.secho(f"Gagal di job {job.id}: {e}", fg="red", err=True)
        typer.echo(f"Perbaiki lalu lanjutkan: python -m studio run --once --job {job.id}", err=True)
        raise typer.Exit(1)
    cost = ctx.db.job_cost(job.id)
    typer.secho(f"Selesai: {job.root / 'render/final.mp4'}", fg="green")
    typer.echo(f"Cover: {job.root / 'render/cover.jpg'}  |  Biaya: ${cost:.4f}")


@app.command()
def stage(
    name: str = typer.Argument(..., help=f"Nama tahap: {', '.join(STAGE_NAMES)}"),
    job_id: str = typer.Option(..., "--job", help="ID job (nama folder di data/jobs)"),
    config: Optional[Path] = typer.Option(None),
    json_logs: bool = typer.Option(False),
) -> None:
    """Jalankan satu tahap saja (selalu dijalankan ulang)."""
    ctx = _ctx(config, json_logs)
    job = Job.open(ctx.settings.jobs_dir, job_id)
    run_stage(ctx, job, get_stage(name))
    typer.secho(f"Tahap {name} selesai untuk job {job.id}", fg="green")


@app.command()
def jobs(config: Optional[Path] = typer.Option(None)) -> None:
    """Daftar job beserta tahap yang sudah selesai."""
    ctx = _ctx(config, False)
    root = ctx.settings.jobs_dir
    if not root.exists():
        typer.echo("Belum ada job.")
        return
    from .pipeline import STAGES
    for d in sorted(root.iterdir()):
        if d.is_dir():
            j = Job(d)
            done = [s.name for s in STAGES if j.exists(s.output)]
            typer.echo(f"{j.id}  [{len(done)}/{len(STAGES)}]  {', '.join(done)}")


@app.command()
def mascot(config: Optional[Path] = typer.Option(None)) -> None:
    """Buat gambar referensi maskot (assets/brand/mascot.png) dari deskripsi di brand.yaml."""
    from .providers.visual.clay import ClayImageProvider, build_prompt
    ctx = _ctx(config, False)
    s = ctx.settings
    cfg = s.visual.clay
    prompt = build_prompt(s.brand.clay_style.style_prompt,
                          "character design sheet: the mascot alone, full body, front view, plain light background",
                          s.brand.clay_style.mascot)
    asset, cached = ClayImageProvider(cfg.model).generate(prompt, s.cache_dir)
    if not cached:
        ctx.record_cost(provider="clay", model=cfg.model, units=1, usd=cfg.usd_per_image)
    dest = s.path(cfg.mascot_reference or "assets/brand/mascot.png")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(asset.path.read_bytes())
    typer.secho(f"Maskot disimpan: {dest}. Cek hasilnya; jalankan ulang setelah mengubah deskripsi jika kurang pas.",
                fg="green")


@app.command()
def serve(config: Optional[Path] = typer.Option(None), json_logs: bool = typer.Option(True),
          host: str = typer.Option("0.0.0.0"), port: int = typer.Option(8000, help="0 = tanpa dashboard")) -> None:
    """Service: dashboard kantor virtual + scheduler + worker antrian + approval Telegram."""
    from .service import serve_forever
    serve_forever(_ctx(config, json_logs), host=host, port=port or None)


@app.command()
def web(config: Optional[Path] = typer.Option(None), host: str = typer.Option("127.0.0.1"),
        port: int = typer.Option(8000)) -> None:
    """Jalankan dashboard saja (tanpa worker)."""
    import uvicorn
    from .web.app import create_app
    uvicorn.run(create_app(_ctx(config, False)), host=host, port=port, log_level="info")


@app.command()
def enqueue(topic: Optional[str] = typer.Option(None), config: Optional[Path] = typer.Option(None)) -> None:
    """Masukkan satu job ke antrian (diproses oleh `serve`)."""
    from .service import make_queue
    ctx = _ctx(config, False)
    job = Job.create(ctx.settings.jobs_dir)
    make_queue(ctx).enqueue(job.id, topic)
    typer.echo(f"Masuk antrian: {job.id}")


@app.command("queue")
def queue_list(config: Optional[Path] = typer.Option(None)) -> None:
    """Lihat isi antrian."""
    from .service import make_queue
    q = make_queue(_ctx(config, False))
    for j in q.list(limit=50):
        typer.echo(f"{j.id}  {j.status:<18} tahap={j.current_stage or '-':<9} percobaan={j.attempts}"
                   + (f"  error={j.error[:80]}" if j.error and j.status != 'awaiting_approval' else ""))


@app.command()
def approve(job_id: str, config: Optional[Path] = typer.Option(None)) -> None:
    """Setujui video yang menunggu approval."""
    from .service import decide, make_queue
    ctx = _ctx(config, False)
    typer.echo(decide(ctx, make_queue(ctx), job_id, "approve"))


@app.command()
def reject(job_id: str, config: Optional[Path] = typer.Option(None)) -> None:
    """Tolak video yang menunggu approval."""
    from .service import decide, make_queue
    ctx = _ctx(config, False)
    typer.echo(decide(ctx, make_queue(ctx), job_id, "reject"))


@app.command("cleanup")
def cleanup_cmd(config: Optional[Path] = typer.Option(None)) -> None:
    """Hapus aset lama sesuai `retention` di config."""
    from .service import cleanup, make_queue
    ctx = _ctx(config, False)
    typer.echo(cleanup(ctx, make_queue(ctx)))


@app.command()
def costs(days: int = typer.Option(7, help="Jumlah hari ke belakang"),
          config: Optional[Path] = typer.Option(None)) -> None:
    """Ringkasan biaya API per hari/provider/model."""
    from .costs import daily_report
    ctx = _ctx(config, False)
    typer.echo(daily_report(ctx.db, days, ctx.settings.budget.daily_usd))


@app.command()
def publish(job_id: str, config: Optional[Path] = typer.Option(None)) -> None:
    """Unggah sekarang video yang sudah di-approve (atau ulangi upload yang gagal)."""
    from .publish import make_publishers, publish_job
    from .service import make_queue
    ctx = _ctx(config, False)
    q = make_queue(ctx)
    job = q.get(job_id)
    if not job:
        raise typer.BadParameter(f"Job {job_id} tidak ada di antrian")
    if job.status not in ("approved", "publish_failed", "published"):
        raise typer.BadParameter(f"Status job {job.status}; approve dulu sebelum upload")
    pubs = make_publishers(ctx)
    if not pubs:
        raise typer.BadParameter("Aktifkan publish.youtube dan/atau publish.instagram di config.yaml")
    typer.echo(publish_job(ctx, q, job_id, None, pubs))


@app.command()
def stats(refresh: bool = typer.Option(False, help="Ambil views terbaru dari platform"),
          config: Optional[Path] = typer.Option(None)) -> None:
    """Daftar video terunggah beserta views."""
    from .publish import publications, refresh_stats
    ctx = _ctx(config, False)
    if refresh:
        refresh_stats(ctx)
    for p in publications(ctx):
        typer.echo(f"{p['job_id']}  {p['platform']:<9} views={p['views'] if p['views'] is not None else '-':<8} {p['url']}")


@app.command("voice-sample")
def voice_sample(text: str = typer.Argument("Gila! Ternyata gurita punya tiga jantung, dan darahnya biru! Serius?"),
                 provider: Optional[str] = typer.Option(None, help="elevenlabs | gemini | edge | espeak"),
                 voice: Optional[str] = typer.Option(None, help="voice_id ElevenLabs / nama suara Gemini"),
                 out: Path = typer.Option(Path("voice_sample.wav")),
                 config: Optional[Path] = typer.Option(None)) -> None:
    """Coba suara narasi tanpa membuat video, untuk memilih suara & gaya."""
    from .providers import factory
    ctx = _ctx(config, False)
    s = ctx.settings
    name = provider or s.tts.provider
    if voice and name == "elevenlabs":
        s.tts.elevenlabs.voice_id = voice
    if voice and name == "gemini":
        s.tts.gemini.voice = voice
    factory.tts(name, s).synthesize(text, out, voice=voice or s.tts.voice, rate=s.tts.rate)
    typer.secho(f"Tersimpan: {out} ({name}). Putar dengan pemutar audio apa saja.", fg="green")


@app.command("youtube-auth")
def youtube_auth() -> None:
    """Sekali saja: izinkan aplikasi mengunggah ke kanal YouTube Anda dan dapatkan YOUTUBE_REFRESH_TOKEN."""
    from urllib.parse import parse_qs, urlparse

    from .config import secret
    from .publish.youtube import auth_url, exchange_code
    load_settings(None)  # memuat .env
    cid, csec = secret("YOUTUBE_CLIENT_ID"), secret("YOUTUBE_CLIENT_SECRET")
    if not (cid and csec):
        raise typer.BadParameter("Isi YOUTUBE_CLIENT_ID dan YOUTUBE_CLIENT_SECRET di .env dulu (lihat README)")
    typer.echo("1. Buka URL ini di browser, login dengan akun pemilik kanal, lalu izinkan:\n")
    typer.echo(auth_url(cid))
    typer.echo("\n2. Browser akan membuka http://localhost:8090/?code=... (halaman error tidak apa-apa).")
    pasted = typer.prompt("   Tempel URL lengkap dari address bar (atau kodenya saja)").strip()
    code = parse_qs(urlparse(pasted).query).get("code", [pasted])[0]
    token = exchange_code(cid, csec, code)
    typer.secho("\nBerhasil. Tambahkan baris ini ke .env (jangan dibagikan):", fg="green")
    typer.echo(f"YOUTUBE_REFRESH_TOKEN={token}")


if __name__ == "__main__":
    app()
