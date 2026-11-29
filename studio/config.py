"""Memuat dan memvalidasi config.yaml, brand.yaml, dan .env."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent


class ChannelCfg(BaseModel):
    niche: str = "Fakta Singkat"
    language: str = "id"
    audience: str = ""
    narration_style: str = ("energik seperti YouTuber hiburan: kalimat pendek dan cepat, banyak penekanan, "
                            "reaksi spontan (\"Gila!\", \"Serius?\"), angka dan kata kunci diucapkan dramatis")
    categories: list[str] = Field(default_factory=lambda: ["sains"])


class VideoCfg(BaseModel):
    width: int = 1080
    height: int = 1920
    fps: int = 30
    min_seconds: float = 25
    max_seconds: float = 58
    outro_seconds: float = 1.2
    target_words: tuple[int, int] = (85, 125)


class PathsCfg(BaseModel):
    data_dir: str = "data"
    assets_dir: str = "assets"


class LLMTarget(BaseModel):
    provider: str
    model: str
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"


class LLMTaskCfg(BaseModel):
    provider: str = "anthropic"
    model: str = "claude-opus-5-5"
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    fallback: list[LLMTarget] = Field(default_factory=list)

    def chain(self) -> list[LLMTarget]:
        return [LLMTarget(provider=self.provider, model=self.model, effort=self.effort), *self.fallback]


class Pricing(BaseModel):
    input: float = 0.0
    output: float = 0.0


class ProviderDef(BaseModel):
    """Provider tambahan yang didefinisikan di config (selain anthropic/gemini bawaan)."""
    type: Literal["openai_compat", "cli"]
    base_url: str | None = None
    api_key_env: str = "OPENAI_API_KEY"
    json_schema: bool = True
    command: list[str] = Field(default_factory=list)
    timeout: int = 600


class LLMCfg(BaseModel):
    tasks: dict[str, LLMTaskCfg] = Field(default_factory=dict)
    providers: dict[str, ProviderDef] = Field(default_factory=dict)
    rate_limit_retries: int = 2
    pricing: dict[str, Pricing] = Field(default_factory=dict)

    def task(self, name: str) -> LLMTaskCfg:
        return self.tasks.get(name) or LLMTaskCfg()


class ReviewCfg(BaseModel):
    enabled: bool = True
    threshold_avg: float = 7.5
    threshold_min: float = 6.0
    max_revisions: int = 2
    on_fail: Literal["stop", "continue"] = "stop"


class SFXCfg(BaseModel):
    enabled: bool = True
    dir: str = "assets/sfx"
    volume_db: float = -14
    max_pops: int = 6


class ElevenLabsCfg(BaseModel):
    voice_id: str = "pNInz6obpgDQGcFmaJgB"   # ganti dengan suara Indonesia dari Voice Library
    model: str = "eleven_multilingual_v2"
    stability: float = 0.3          # rendah = lebih ekspresif/naik-turun
    similarity_boost: float = 0.8
    style: float = 0.6              # tinggi = lebih dramatis
    speed: float = 1.1              # 0.7 - 1.2
    usd_per_1k_chars: float = 0.17  # paket Starter $5 / 30k karakter (perkiraan untuk laporan biaya)


class GeminiTTSCfg(BaseModel):
    model: str = "gemini-2.5-flash-preview-tts"
    voice: str = "Puck"             # Puck (ceria), Fenrir (bersemangat), Charon (dalam/serius)
    style: str | None = None        # arahan gaya; kosong = gaya narator YouTube heboh bawaan
    usd_per_1k_chars: float = 0.01  # perkiraan


class TTSCfg(BaseModel):
    provider: str = "edge"
    fallback: str | list[str] | None = None   # mis. ["edge", "espeak"]: dicoba berurutan jika provider utama gagal
    elevenlabs: ElevenLabsCfg = Field(default_factory=ElevenLabsCfg)
    gemini: GeminiTTSCfg = Field(default_factory=GeminiTTSCfg)

    def chain(self) -> list[str]:
        fb = [self.fallback] if isinstance(self.fallback, str) else list(self.fallback or [])
        out: list[str] = []
        for name in [self.provider, *fb]:
            if name and name not in out:
                out.append(name)
        return out
    voice: str = "id-ID-ArdiNeural"
    rate: str = "+8%"
    fast_rate: str = "+18%"
    scene_gap_seconds: float = 0.12
    whisper: bool = True            # pakai faster-whisper jika TTS tidak memberi timestamp
    whisper_model: str = "small"


class ClayCfg(BaseModel):
    model: str = "imagen-4.0-fast-generate-001"
    usd_per_image: float = 0.02
    max_images_per_video: int = 6
    monthly_budget_idr: float = 200_000
    idr_per_usd: float = 16_500
    mascot_reference: str | None = "assets/brand/mascot.png"

    @property
    def monthly_budget_usd(self) -> float:
        return self.monthly_budget_idr / self.idr_per_usd


class VisualCfg(BaseModel):
    mode: Literal["pexels", "clay", "hybrid"] = "pexels"
    clay: ClayCfg = Field(default_factory=ClayCfg)
    provider: str = "pexels"
    fallback_provider: str | None = "placeholder"
    shot_seconds: float = 3.0
    stop_motion: bool = True
    stop_motion_fps: int = 12
    jitter_px: int = 3


class MusicCfg(BaseModel):
    enabled: bool = True
    dir: str = "assets/music"
    volume_db: float = -18
    duck: bool = True


class RenderCfg(BaseModel):
    preset: str = "veryfast"
    crf: int = 20
    # suara "dubbing YouTube": buang dengung rendah, kompresi agar padat & lantang, tambah kejelasan 3 kHz
    voice_fx: str = ("highpass=f=80,acompressor=threshold=-20dB:ratio=3.5:attack=5:release=80:makeup=2,"
                     "equalizer=f=3200:t=q:w=1.2:g=3")
    max_bitrate: str = "6M"     # batas bitrate: 58 dtk ~ 45 MB (muat di Telegram 50 MB, upload lebih cepat)
    buffer_size: str = "12M"
    audio_bitrate: str = "160k"
    loudness_lufs: float = -14
    workers: int = 2


class ScheduleCfg(BaseModel):
    enabled: bool = True
    timezone: str = "Asia/Jakarta"
    times: list[str] = Field(default_factory=lambda: ["07:00", "17:00"])   # jam membuat video
    max_per_day: int = 2
    daily_report: str = "21:00"
    cleanup: str = "03:30"


class QueueCfg(BaseModel):
    max_attempts: int = 3
    backoff_minutes: float = 5
    poll_seconds: int = 20


class RetentionCfg(BaseModel):
    job_days: int = 14        # folder job lama dihapus (kecuali yang menunggu approval)
    cache_days: int = 30      # cache stok/gambar
    keep_final_days: int = 60 # final.mp4 & cover di outbox


class PublishCfg(BaseModel):
    mode: Literal["draft", "auto"] = "draft"   # draft: tunggu approve; auto: upload tanpa approval
    outbox_dir: str = "outbox"
    youtube: bool = False
    instagram: bool = False
    youtube_privacy: Literal["public", "unlisted", "private"] = "public"
    youtube_category: str = "27"               # 27 = Education
    instagram_share_to_feed: bool = True
    graph_version: str = "v23.0"               # versi Instagram Graph API
    instagram_api_host: str = "graph.facebook.com"   # atau graph.instagram.com (token Instagram Login)
    ai_disclosure: str = "Konten ini dibuat dengan bantuan AI."
    stats_refresh: str = "06:00"               # ambil jumlah views tiap hari

    @property
    def enabled(self) -> bool:
        return self.youtube or self.instagram


class BudgetCfg(BaseModel):
    daily_usd: float = 2.0


class FontCfg(BaseModel):
    file: str
    family: str


class BrandColors(BaseModel):
    primary: str = "#1E2A78"
    accent: str = "#FFC93C"
    text: str = "#FFFFFF"
    outline: str = "#0B0F2E"


class SafeZone(BaseModel):
    top_pct: float = 10
    bottom_pct: float = 20
    left_pct: float = 6
    right_pct: float = 16


class SubtitleStyle(BaseModel):
    font_size: int = 82
    max_words_per_line: int = 4
    max_chars_per_line: int = 16
    outline: int = 7
    shadow: int = 3
    active_scale: int = 115
    position_y_pct: float = 72


class HookStyle(BaseModel):
    font_size: int = 104
    seconds: float = 2.4
    position_y_pct: float = 30


class Watermark(BaseModel):
    text: str = ""
    logo: str | None = None
    font_size: int = 38
    opacity: float = 0.8


class Outro(BaseModel):
    cta_text: str = "Follow buat fakta lainnya!"
    seconds: float = 2.2


class CoverStyle(BaseModel):
    font_size: int = 150
    position_y_pct: float = 40


class Grade(BaseModel):
    saturation: float = 1.1
    contrast: float = 1.05
    vignette: bool = True
    grain: int = 5


class ClayStyle(BaseModel):
    style_prompt: str = ""
    mascot: str = ""


class Brand(BaseModel):
    name: str = "AI Studio"
    handle: str = ""
    colors: BrandColors = Field(default_factory=BrandColors)
    fonts: dict[str, FontCfg]
    safe_zone: SafeZone = Field(default_factory=SafeZone)
    subtitle: SubtitleStyle = Field(default_factory=SubtitleStyle)
    hook: HookStyle = Field(default_factory=HookStyle)
    watermark: Watermark = Field(default_factory=Watermark)
    outro: Outro = Field(default_factory=Outro)
    cover: CoverStyle = Field(default_factory=CoverStyle)
    grade: Grade = Field(default_factory=Grade)
    clay_style: ClayStyle = Field(default_factory=ClayStyle)


class Settings(BaseModel):
    channel: ChannelCfg = Field(default_factory=ChannelCfg)
    video: VideoCfg = Field(default_factory=VideoCfg)
    paths: PathsCfg = Field(default_factory=PathsCfg)
    llm: LLMCfg = Field(default_factory=LLMCfg)
    tts: TTSCfg = Field(default_factory=TTSCfg)
    visual: VisualCfg = Field(default_factory=VisualCfg)
    music: MusicCfg = Field(default_factory=MusicCfg)
    render: RenderCfg = Field(default_factory=RenderCfg)
    budget: BudgetCfg = Field(default_factory=BudgetCfg)
    review: ReviewCfg = Field(default_factory=ReviewCfg)
    schedule: ScheduleCfg = Field(default_factory=ScheduleCfg)
    queue: QueueCfg = Field(default_factory=QueueCfg)
    retention: RetentionCfg = Field(default_factory=RetentionCfg)
    publish: PublishCfg = Field(default_factory=PublishCfg)
    sfx: SFXCfg = Field(default_factory=SFXCfg)
    brand: Brand
    root: Path = ROOT

    # --- path helpers -------------------------------------------------
    def path(self, rel: str | Path) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else self.root / p

    @property
    def data_dir(self) -> Path:
        return self.path(self.paths.data_dir)

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def outbox_dir(self) -> Path:
        return self.path(self.publish.outbox_dir)

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "studio.db"

    @property
    def fonts_dir(self) -> Path:
        return self.path(self.paths.assets_dir) / "fonts"

    def prompt(self, name: str) -> str:
        return (self.root / "config" / "prompts" / f"{name}.md").read_text(encoding="utf-8")


def _read_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_settings(config_path: str | Path | None = None, root: Path = ROOT) -> Settings:
    """Urutan: argumen > $STUDIO_CONFIG > config/config.yaml > config/config.example.yaml."""
    load_dotenv(root / ".env", override=False)
    candidates = [config_path, os.environ.get("STUDIO_CONFIG"),
                  root / "config" / "config.yaml", root / "config" / "config.example.yaml"]
    cfg_file = next(Path(c) for c in candidates if c and Path(c).exists())
    data = _read_yaml(cfg_file)
    brand_file = Path(data.pop("brand_file", root / "config" / "brand.yaml"))
    if not brand_file.is_absolute():
        brand_file = root / brand_file
    data["brand"] = _read_yaml(brand_file)
    data["root"] = root
    return Settings.model_validate(data)


def secret(name: str) -> str | None:
    """Ambil rahasia dari environment (.env). Nilainya tidak pernah di-log."""
    val = os.environ.get(name)
    return val.strip() if val and val.strip() else None


SECRET_ENV_KEYS = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "PEXELS_API_KEY", "PIXABAY_API_KEY",
                   "ELEVENLABS_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "TELEGRAM_BOT_TOKEN",
                   "DASHBOARD_PASSWORD", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN",
                   "INSTAGRAM_ACCESS_TOKEN")
