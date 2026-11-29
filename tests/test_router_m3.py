from types import SimpleNamespace

import pytest

from studio.config import LLMTarget, ProviderDef
from studio.costs import daily_report
from studio.models import IdeaBatch
from studio.providers.llm import router
from studio.providers.llm.base import LLMError
from studio.providers.llm.cli_agent import CLIAgentProvider, extract_json
from studio.providers.llm.fake import SAMPLE_IDEAS
from studio.providers.llm.openai_compat import OpenAICompatProvider


def test_extract_json_variants():
    j = SAMPLE_IDEAS.model_dump_json()
    assert extract_json(f"Berikut hasilnya:\n```json\n{j}\n```") == j
    assert extract_json(f"ok {j} selesai") == j
    assert extract_json('pre {"a": "kurung } di string", "b": {"c": 1}} post') == '{"a": "kurung } di string", "b": {"c": 1}}'
    with pytest.raises(LLMError):
        extract_json("tidak ada json")


def test_cli_agent_runs_command_with_prompt():
    seen = {}

    def runner(args, **kw):
        seen["args"] = args
        return SimpleNamespace(returncode=0, stdout="```json\n" + SAMPLE_IDEAS.model_dump_json() + "\n```", stderr="")

    p = CLIAgentProvider("gemini_cli", ["gemini", "-p", "{prompt}"], runner=runner)
    res = p.generate_json(system="SYS", prompt="Buat ide", schema=IdeaBatch, model="")
    assert res.data.ideas and res.input_tokens == 0
    assert seen["args"][:2] == ["gemini", "-p"] and "Buat ide" in seen["args"][2] and "JSON Schema" in seen["args"][2]


def test_cli_agent_error_code():
    p = CLIAgentProvider("x", ["x", "{prompt}"], runner=lambda a, **k: SimpleNamespace(returncode=1, stdout="", stderr="auth"))
    with pytest.raises(LLMError, match="auth"):
        p.generate_json(system="", prompt="", schema=IdeaBatch, model="")


def test_openai_compat_parses():
    seen = {}

    def create(**kw):
        seen.update(kw)
        msg = SimpleNamespace(content=SAMPLE_IDEAS.model_dump_json(), refusal=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")],
                               usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20))

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    res = OpenAICompatProvider("openrouter", client=client).generate_json(system="s", prompt="p", schema=IdeaBatch, model="m")
    assert (res.input_tokens, res.output_tokens) == (10, 20)
    assert seen["response_format"]["json_schema"]["strict"] is True
    assert seen["messages"][0] == {"role": "system", "content": "s"}


def test_custom_provider_from_config(ctx, monkeypatch):
    ctx.settings.llm.providers["mycli"] = ProviderDef(type="cli", command=["nonexistent-cli-xyz", "{prompt}"])
    t = ctx.settings.llm.tasks["idea"]
    t.provider, t.model, t.fallback = "mycli", "", [LLMTarget(provider="fake", model="fake")]
    res = router.generate(ctx, "idea", system="", prompt="", schema=IdeaBatch)
    assert res.provider == "fake"  # CLI tidak terpasang -> fallback


def test_rate_limit_retry_then_success(ctx, monkeypatch):
    waits = []
    monkeypatch.setattr(router, "sleep", waits.append)

    class Flaky:
        name = "flaky"
        n = 0

        def generate_json(self, **kw):
            self.n += 1
            if self.n < 3:
                raise RuntimeError("Error code: 429 rate limit")
            from studio.providers.llm.base import LLMResult
            return LLMResult(data=SAMPLE_IDEAS, provider="flaky", model="m")

    router.register(Flaky())
    t = ctx.settings.llm.tasks["idea"]
    t.provider, t.model, t.fallback = "flaky", "m", []
    assert router.generate(ctx, "idea", system="", prompt="", schema=IdeaBatch).provider == "flaky"
    assert waits == [5, 10]


def test_is_rate_limit():
    assert router.is_rate_limit(RuntimeError("429 Too Many Requests"))
    assert router.is_rate_limit(type("RateLimitError", (Exception,), {})("x"))
    assert not router.is_rate_limit(ValueError("schema salah"))


def test_daily_report(ctx):
    assert "Belum ada" in daily_report(ctx.db)
    ctx.db.add_cost(job_id="j", stage="script", provider="anthropic", model="claude-opus-5-5",
                    input_tokens=1000, output_tokens=500, usd=0.014)
    rep = daily_report(ctx.db, 1, 2.0)
    assert "$0.014" in rep and "anthropic/claude-opus-5-5" in rep and "anggaran $2.00" in rep
