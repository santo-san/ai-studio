from types import SimpleNamespace

import pytest

from studio.models import IdeaBatch, Script
from studio.providers.llm import router
from studio.providers.llm.anthropic_provider import AnthropicProvider
from studio.providers.llm.base import LLMError, LLMRefusal, strict_json_schema
from studio.providers.llm.fake import SAMPLE_IDEAS


class FakeMessages:
    def __init__(self, resp):
        self.resp = resp
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.resp


def make_client(text="", stop_reason="end_turn"):
    resp = SimpleNamespace(
        stop_reason=stop_reason, stop_details=None, model="claude-opus-5-5",
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=1200, output_tokens=800, cache_read_input_tokens=0))
    msgs = FakeMessages(resp)
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs)), msgs


def test_strict_schema_closes_objects():
    schema = strict_json_schema(Script)

    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                yield node
            for v in node.values():
                yield from objects(v)
        elif isinstance(node, list):
            for v in node:
                yield from objects(v)

    objs = list(objects(schema))
    assert objs
    for o in objs:
        assert o["additionalProperties"] is False
        assert set(o["required"]) == set(o["properties"])
    # nama properti 'title' di model lain tidak boleh terhapus; keyword 'title' schema harus hilang
    assert "title" not in schema


def test_anthropic_provider_parses_json_and_sends_effort():
    client, msgs = make_client(SAMPLE_IDEAS.model_dump_json())
    p = AnthropicProvider(client=client)
    res = p.generate_json(system="s", prompt="p", schema=IdeaBatch, model="claude-opus-5-5", effort="high")
    assert res.data.ideas[0].topic.startswith("Gurita")
    assert res.input_tokens == 1200 and res.output_tokens == 800
    assert msgs.kwargs["output_config"]["effort"] == "high"
    assert msgs.kwargs["output_config"]["format"]["type"] == "json_schema"
    assert msgs.kwargs["model"] == "claude-opus-5-5"
    assert "thinking" not in msgs.kwargs  # Opus 5.5: thinking tidak boleh dimatikan; dikontrol lewat effort


def test_anthropic_refusal_and_truncation():
    client, _ = make_client("", stop_reason="refusal")
    with pytest.raises(LLMRefusal):
        AnthropicProvider(client=client).generate_json(system="", prompt="", schema=IdeaBatch, model="m")
    client, _ = make_client("{", stop_reason="max_tokens")
    with pytest.raises(LLMError):
        AnthropicProvider(client=client).generate_json(system="", prompt="", schema=IdeaBatch, model="m")


def test_anthropic_invalid_json():
    client, _ = make_client('{"ideas": "bukan list"}')
    with pytest.raises(LLMError):
        AnthropicProvider(client=client).generate_json(system="", prompt="", schema=IdeaBatch, model="m")


def test_missing_key_is_clear_error():
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        AnthropicProvider()


def test_router_records_cost_with_pricing(ctx, monkeypatch):
    client, _ = make_client(SAMPLE_IDEAS.model_dump_json())
    router.register(AnthropicProvider(client=client))
    ctx.settings.llm.tasks["idea"].provider = "anthropic"
    ctx = ctx.for_stage("job1", "idea")
    router.generate(ctx, "idea", system="s", prompt="p", schema=IdeaBatch)
    # 1200 * $4/1M + 800 * $20/1M = 0.0048 + 0.016
    assert ctx.db.job_cost("job1") == pytest.approx(0.0208)


def test_budget_stops_run(ctx):
    from studio.context import BudgetExceeded
    ctx.settings.budget.daily_usd = 0.01
    ctx.db.add_cost(job_id="x", stage="s", provider="p", model="m", usd=0.02)
    with pytest.raises(BudgetExceeded):
        router.generate(ctx, "idea", system="", prompt="", schema=IdeaBatch)
