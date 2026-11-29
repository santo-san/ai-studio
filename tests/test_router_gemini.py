from types import SimpleNamespace

import pytest

from studio.models import IdeaBatch
from studio.providers.llm import router
from studio.providers.llm.base import LLMError
from studio.providers.llm.fake import SAMPLE_IDEAS, FakeProvider
from studio.providers.llm.gemini_provider import GeminiProvider


class Boom:
    name = "boom"

    def generate_json(self, **kw):
        raise RuntimeError("rate limit 429")


def test_router_falls_back(ctx):
    from studio.config import LLMTarget
    router.register(Boom())
    t = ctx.settings.llm.tasks["idea"]
    t.provider, t.model = "boom", "x"
    t.fallback = [LLMTarget(provider="fake", model="fake")]
    sctx = ctx.for_stage("j", "idea")
    res = router.generate(sctx, "idea", system="", prompt="p", schema=IdeaBatch)
    assert res.provider == "fake"
    assert any(e["type"] == "llm_call" for e in ctx.db.events())


def test_router_all_fail(ctx):
    router.register(Boom())
    t = ctx.settings.llm.tasks["idea"]
    t.provider, t.fallback = "boom", []
    with pytest.raises(LLMError, match="Semua provider gagal"):
        router.generate(ctx, "idea", system="", prompt="p", schema=IdeaBatch)


def test_gemini_provider_parses_and_counts_tokens():
    seen = {}

    def generate_content(model, contents, config):
        seen.update(model=model, config=config)
        return SimpleNamespace(text=SAMPLE_IDEAS.model_dump_json(), candidates=[],
                               usage_metadata=SimpleNamespace(prompt_token_count=500, candidates_token_count=300,
                                                              thoughts_token_count=100))

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    res = GeminiProvider(client=client).generate_json(system="sys", prompt="p", schema=IdeaBatch,
                                                      model="gemini-flash-latest")
    assert len(res.data.ideas) == 3
    assert (res.input_tokens, res.output_tokens) == (500, 400)
    assert seen["config"].response_mime_type == "application/json"
    assert seen["config"].system_instruction == "sys"


def test_gemini_empty_response():
    client = SimpleNamespace(models=SimpleNamespace(
        generate_content=lambda **kw: SimpleNamespace(text=None, candidates=[SimpleNamespace(finish_reason="SAFETY")])))
    with pytest.raises(LLMError, match="SAFETY"):
        GeminiProvider(client=client).generate_json(system="", prompt="", schema=IdeaBatch, model="m")


def test_gemini_missing_key():
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiProvider()
