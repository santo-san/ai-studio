"""Memilih provider LLM per tugas dan mencatat biaya.

Milestone 1: satu provider per tugas. Milestone 3 menambah rantai fallback, Gemini,
OpenAI-compatible, dan adapter CLI agent.
"""

from __future__ import annotations

from ...context import Context
from .base import LLMProvider, LLMResult, M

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
        elif name == "fake":
            from .fake import FakeProvider
            _registry[name] = FakeProvider()
        else:
            raise ValueError(f"Provider LLM tidak dikenal: {name}")
    return _registry[name]


def generate(ctx: Context, task: str, *, system: str, prompt: str, schema: type[M]) -> LLMResult[M]:
    ctx.check_budget()
    cfg = ctx.settings.llm.task(task)
    provider = _provider(cfg.provider)
    model = cfg.model if cfg.provider != "fake" else "fake"
    result = provider.generate_json(system=system, prompt=prompt, schema=schema, model=model, effort=cfg.effort)
    ctx.record_cost(provider=result.provider, model=cfg.model if cfg.provider != "fake" else "fake",
                    input_tokens=result.input_tokens, output_tokens=result.output_tokens)
    return result
