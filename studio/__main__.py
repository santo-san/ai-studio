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
    """Jalankan pipeline. Scheduler (tanpa --once) datang di milestone 5."""
    if not once:
        typer.echo("Mode terjadwal belum tersedia (milestone 5). Pakai --once.", err=True)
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
def costs(days: int = typer.Option(7, help="Jumlah hari ke belakang"),
          config: Optional[Path] = typer.Option(None)) -> None:
    """Ringkasan biaya API per hari/provider/model."""
    from .costs import daily_report
    ctx = _ctx(config, False)
    typer.echo(daily_report(ctx.db, days, ctx.settings.budget.daily_usd))


if __name__ == "__main__":
    app()
