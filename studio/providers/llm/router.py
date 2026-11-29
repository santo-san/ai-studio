"""Memilih provider LLM per tugas, fallback otomatis, dan mencatat biaya.

Tiap tugas di config punya provider utama + daftar `fallback`. Jika provider gagal (key belum
diisi, rate limit, error jaringan, output tidak valid), provider berikutnya dicoba.
"""

from __future__ import annotations

import time

from ...config import Settings
from ...context import BudgetExceeded, Context
from .base import LLMError, LLMProvider, LLMResult, M

sleep = time.sleep  # bisa diganti di test

_registry: dict[str, LLMProvider] = {}


def register(provider: LLMProvider) -> None:
    """Pasang instance provider (dipakai test untuk menyuntik mock)."""
    _registry[provider.name] = provider


def reset() -> None:
    _registry.clear()


def is_rate_limit(e: Exception) -> bool:
    status = getattr(e, "status_code", None) or getattr(e, "code", None)
    msg = str(e).lower()
    return status == 429 or "429" in msg or "rate limit" in msg or "resource_exhausted" in msg \
        or "overloaded" in msg or type(e).__name__ in {"RateLimitError", "OverloadedError"}


def _provider(name: str, settings: Settings | None = None) -> LLMProvider:
    if name not in _registry:
        custom = settings.llm.providers.get(name) if settings else None
        if custom and custom.type == "openai_compat":
            from .openai_compat import OpenAICompatProvider
            _registry[name] = OpenAICompatProvider(name, base_url=custom.base_url,
                                                   api_key_env=custom.api_key_env, json_schema=custom.json_schema)
        elif custom and custom.type == "cli":
            from .cli_agent import CLIAgentProvider
            _registry[name] = CLIAgentProvider(name, custom.command, custom.timeout)
        elif name == "anthropic":
            from .anthropic_provider import AnthropicProvider
            _registry[name] = AnthropicProvider()
        elif name == "gemini":
            from .gemini_provider import GeminiProvider
            _registry[name] = GeminiProvider()
        elif name == "openai":
            from .openai_compat import OpenAICompatProvider
            _registry[name] = OpenAICompatProvider("openai")
        elif name == "fake":
            from .fake import FakeProvider
            _registry[name] = FakeProvider()
        else:
            raise ValueError(f"Provider LLM tidak dikenal: {name}")
    return _registry[name]


def generate(ctx: Context, task: str, *, system: str, prompt: str, schema: type[M]) -> LLMResult[M]:
    errors: list[str] = []
    for target in ctx.settings.llm.task(task).chain():
        ctx.check_budget()
        model = target.model if target.provider != "fake" else "fake"
        try:
            provider = _provider(target.provider, ctx.settings)
            result = None
            for attempt in range(ctx.settings.llm.rate_limit_retries + 1):
                try:
                    result = provider.generate_json(system=system, prompt=prompt, schema=schema,
                                                    model=model, effort=target.effort)
                    break
                except Exception as e:
                    if not is_rate_limit(e) or attempt == ctx.settings.llm.rate_limit_retries:
                        raise
                    wait = 5 * 2 ** attempt
                    ctx.log.warning("llm_rate_limited", provider=target.provider, wait_s=wait)
                    sleep(wait)
        except BudgetExceeded:
            raise
        except Exception as e:  # coba provider berikutnya
            errors.append(f"{target.provider}/{target.model}: {type(e).__name__}: {e}")
            ctx.log.warning("llm_failed", task=task, provider=target.provider, model=target.model,
                            error=f"{type(e).__name__}: {e}")
            continue
        ctx.record_cost(provider=result.provider, model=model,
                        input_tokens=result.input_tokens, output_tokens=result.output_tokens)
        ctx.emit("llm_call", task=task, provider=result.provider, model=result.model)
        return result
    raise LLMError(f"Semua provider gagal untuk tugas '{task}': " + " | ".join(errors))
