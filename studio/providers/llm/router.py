"""Memilih provider LLM per tugas, fallback otomatis, dan mencatat biaya.

Tiap tugas di config punya provider utama + daftar `fallback`. Jika provider gagal (key belum
diisi, rate limit, error jaringan, output tidak valid), provider berikutnya dicoba.
"""

from __future__ import annotations

from ...context import BudgetExceeded, Context
from .base import LLMError, LLMProvider, LLMResult, M

_registry: dict[str, LLMProvider] = {}


def register(provider: LLMProvider) -> None:
    """Pasang instance provider (dipakai test untuk menyuntik mock)."""
    _registry[provider.name] = provider


def reset() -> None:
    _registry.clear()


def _provider(name: str) -> LLMProvider:
    if name not in _registry:
        if name == "anthropic":
            from .anthropic_provider import AnthropicProvider
            _registry[name] = AnthropicProvider()
        elif name == "gemini":
            from .gemini_provider import GeminiProvider
            _registry[name] = GeminiProvider()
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
            provider = _provider(target.provider)
            result = provider.generate_json(system=system, prompt=prompt, schema=schema,
                                            model=model, effort=target.effort)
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
