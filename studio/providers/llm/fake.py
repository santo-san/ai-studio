"""LLM palsu yang deterministik: untuk test dan demo offline (`llm.tasks.*.provider: fake`)."""

from __future__ import annotations

from ...models import Idea, IdeaBatch, PlatformMeta, ReviewScores, ReviewVerdict, Scene, Script
from .base import LLMResult, M

SAMPLE_IDEAS = IdeaBatch(ideas=[
    Idea(topic="Gurita punya tiga jantung dan darah biru", category="hewan",
         angle="Organ yang terdengar seperti fiksi ilmiah", hook_idea="Hewan ini punya tiga jantung",
         score=8.6, reason="Angka mengejutkan, mudah divisualkan"),
    Idea(topic="Madu tidak pernah basi", category="sains",
         angle="Madu ribuan tahun di makam Mesir masih bisa dimakan", hook_idea="Makanan yang tidak pernah basi",
         score=8.1, reason="Kontra-intuitif"),
    Idea(topic="Tulang manusia lebih kuat dari beton", category="tubuh manusia",
         angle="Perbandingan kekuatan per ukuran", hook_idea="Tulangmu lebih kuat dari beton",
         score=7.7, reason="Relatable"),
])

SAMPLE_SCRIPT = Script(
    format="fakta_cepat",
    hook_variants=["Ada hewan yang punya tiga jantung.", "Darah hewan ini warnanya biru.",
                   "Satu jantung saja tidak cukup buat hewan ini."],
    hook="Ada hewan yang punya tiga jantung, dan darahnya biru.",
    hook_on_screen="3 jantung, darah biru",
    cover_text="Jantungnya ADA TIGA",
    scenes=[
        Scene(narration="Ada hewan yang punya tiga jantung, dan darahnya biru.",
              on_screen_keywords=["tiga jantung", "biru"], visual_query="octopus underwater",
              visual_description="an octopus swimming over a coral reef", est_seconds=4),
        Scene(narration="Namanya gurita. Dua jantungnya memompa darah ke insang buat ambil oksigen.",
              on_screen_keywords=["gurita", "insang"], visual_query="octopus close up",
              visual_description="close-up of an octopus breathing", est_seconds=6),
        Scene(narration="Jantung ketiga mengalirkan darah ke seluruh tubuhnya.",
              on_screen_keywords=["ketiga"], visual_query="octopus tentacles",
              visual_description="octopus tentacles moving", est_seconds=4),
        Scene(narration="Darahnya biru karena memakai tembaga, bukan zat besi seperti darah kita.",
              on_screen_keywords=["tembaga", "zat besi"], visual_query="blue liquid laboratory",
              visual_description="blue liquid in a glass beaker", est_seconds=6),
        Scene(narration="Uniknya, jantung utama gurita berhenti berdetak saat dia berenang. Makanya gurita lebih suka merangkak.",
              on_screen_keywords=["berhenti", "merangkak"], visual_query="octopus crawling seabed",
              visual_description="octopus crawling on the seabed", est_seconds=7),
        Scene(narration="Kamu baru tahu fakta ini? Follow buat fakta unik lainnya!",
              on_screen_keywords=["Follow"], visual_query="ocean waves aerial",
              visual_description="ocean surface from above", est_seconds=4),
    ],
    cta="Follow buat fakta unik lainnya!",
    meta=PlatformMeta(
        youtube_title="Gurita Punya 3 Jantung dan Darah Biru?! #shorts",
        youtube_description="Fakta unik tentang jantung dan darah gurita. Kenapa darahnya biru?",
        youtube_tags=["gurita", "fakta unik", "hewan laut", "sains"],
        instagram_caption="Ternyata gurita punya tiga jantung! Kamu sudah tahu?",
        hashtags=["#shorts", "#faktaunik", "#gurita", "#sains", "#hewan"],
    ),
    sources_hint=["Smithsonian Ocean", "National Geographic"],
)


SAMPLE_REVIEW = ReviewVerdict(
    scores=ReviewScores(fact_accuracy=9, clarity=8.5, policy_safety=10, hook_strength=8,
                        readability=8.5, brand_consistency=8),
    issues=[], suggestions=["Pertahankan hook angka"], best_hook_index=0,
    fact_check_notes="Gurita memang punya tiga jantung dan hemosianin berbasis tembaga.")


class FakeProvider:
    name = "fake"

    def __init__(self, responses: dict[type, list] | None = None):
        self.responses = responses or {}
        self.calls: list[dict] = []

    def generate_json(self, *, system: str, prompt: str, schema: type[M],
                      model: str = "fake", effort: str = "medium") -> LLMResult[M]:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema.__name__})
        queue = self.responses.get(schema)
        if queue:
            data = queue.pop(0) if len(queue) > 1 else queue[0]
        elif schema is IdeaBatch:
            data = SAMPLE_IDEAS
        elif schema is Script:
            data = SAMPLE_SCRIPT
        elif schema is ReviewVerdict:
            data = SAMPLE_REVIEW
        else:
            raise NotImplementedError(schema)
        return LLMResult(data=schema.model_validate(data.model_dump()), provider="fake", model="fake",
                         input_tokens=len(prompt) // 4, output_tokens=200)
