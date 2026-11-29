"""Skema data antar tahap. Tiap tahap membaca/menulis model ini sebagai JSON di folder job."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ---------- dihasilkan LLM (tanpa constraint numerik agar kompatibel structured output) ----------
class Idea(BaseModel):
    topic: str = Field(description="Topik singkat, misal 'Gurita punya tiga jantung'")
    category: str
    angle: str = Field(description="Sudut pandang yang membuatnya menarik")
    hook_idea: str
    score: float = Field(description="Skor 0-10")
    reason: str


class IdeaBatch(BaseModel):
    ideas: list[Idea]


class Scene(BaseModel):
    narration: str
    on_screen_keywords: list[str]
    visual_query: str = Field(description="Kata kunci bahasa Inggris untuk stok video")
    visual_description: str
    est_seconds: float
    list_number: int = Field(0, description="Nomor poin untuk format listicle (1, 2, 3...), 0 jika bukan poin")


class PlatformMeta(BaseModel):
    youtube_title: str
    youtube_description: str
    youtube_tags: list[str]
    instagram_caption: str
    hashtags: list[str]


class Script(BaseModel):
    format: Literal["fakta_cepat", "listicle", "storytelling"]
    hook_variants: list[str]
    hook: str
    hook_on_screen: str
    cover_text: str
    scenes: list[Scene]
    cta: str
    meta: PlatformMeta
    sources_hint: list[str]

    def word_count(self) -> int:
        return sum(len(s.narration.split()) for s in self.scenes)


class ReviewScores(BaseModel):
    fact_accuracy: float = Field(description="0-10: fakta benar dan tidak menyesatkan")
    clarity: float = Field(description="0-10: mudah dipahami sekali dengar")
    policy_safety: float = Field(description="0-10: aman untuk kebijakan YouTube/Instagram dan semua umur")
    hook_strength: float = Field(description="0-10: 3 detik pertama membuat berhenti scroll")
    readability: float = Field(description="0-10: teks layar singkat dan terbaca di HP")
    brand_consistency: float = Field(description="0-10: gaya bahasa dan format sesuai channel")

    def values(self) -> list[float]:
        return [self.fact_accuracy, self.clarity, self.policy_safety, self.hook_strength,
                self.readability, self.brand_consistency]

    def average(self) -> float:
        return sum(self.values()) / 6


class ReviewVerdict(BaseModel):
    scores: ReviewScores
    issues: list[str] = Field(description="Masalah konkret, sebut adegan yang bermasalah")
    suggestions: list[str] = Field(description="Saran perbaikan yang bisa langsung dipakai penulis")
    best_hook_index: int = Field(description="Indeks (mulai 0) hook_variants terkuat")
    fact_check_notes: str


class ReviewRound(BaseModel):
    round: int
    verdict: ReviewVerdict
    average: float
    passed: bool


class ReviewReport(BaseModel):
    passed: bool
    rounds: list[ReviewRound]
    reviewer: str
    threshold_avg: float
    threshold_min: float


# ---------- dihasilkan pipeline ----------
class WordTiming(BaseModel):
    text: str
    start: float
    end: float
    scene: int = 0


class SceneTiming(BaseModel):
    index: int
    start: float
    end: float


class VoiceResult(BaseModel):
    provider: str
    voice: str
    rate: str
    duration: float
    audio_file: str = "audio/narration.wav"
    scenes: list[SceneTiming]
    words: list[WordTiming]
    timing_source: Literal["tts", "estimated", "whisper"] = "tts"


class Credit(BaseModel):
    author: str = ""
    url: str = ""
    source: str = ""


class Shot(BaseModel):
    index: int
    scene: int
    start: float
    duration: float
    kind: Literal["video", "image"] = "video"
    path: str
    source_offset: float = 0.0
    query: str = ""
    credit: Credit = Field(default_factory=Credit)


class VisualPlan(BaseModel):
    total_duration: float
    shots: list[Shot]


class QCCheck(BaseModel):
    name: str
    passed: bool
    detail: str = ""


class QCReport(BaseModel):
    passed: bool
    checks: list[QCCheck]
    duration: float = 0.0
