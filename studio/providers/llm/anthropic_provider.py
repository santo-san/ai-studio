"""Claude via Anthropic API (SDK resmi) dengan structured output JSON."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from ...config import secret
from .base import LLMError, LLMRefusal, LLMResult, M, strict_json_schema

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, client: Any | None = None, max_tokens: int = 16000):
        if client is None:
            import anthropic

            key = secret("ANTHROPIC_API_KEY")
            if not key:
                raise LLMError("ANTHROPIC_API_KEY belum diisi di .env")
            client = anthropic.Anthropic(api_key=key, max_retries=3, timeout=300)
        self.client = client
        self.max_tokens = max_tokens

    def generate_json(self, *, system: str, prompt: str, schema: type[M],
                      model: str, effort: str = "medium") -> LLMResult[M]:
        resp = self.client.beta.messages.create(
            model=model,
            max_tokens=self.max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={
                "effort": effort,
                "format": {"type": "json_schema", "schema": strict_json_schema(schema)},
            },
            # Jika model menolak karena false positive classifier, server mengulang di model cadangan.
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        usage = getattr(resp, "usage", None)
        in_tok = int(getattr(usage, "input_tokens", 0) or 0) + int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        out_tok = int(getattr(usage, "output_tokens", 0) or 0)

        if resp.stop_reason == "refusal":
            raise LLMRefusal(f"Model menolak permintaan: {getattr(resp, 'stop_details', None)}")
        if resp.stop_reason == "max_tokens":
            raise LLMError("Output terpotong (max_tokens). Naikkan max_tokens atau turunkan effort.")

        text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), None)
        if not text:
            raise LLMError("Respons tanpa blok teks")
        try:
            data = schema.model_validate_json(text)
        except ValidationError as e:
            raise LLMError(f"JSON dari model tidak valid: {e}") from e
        return LLMResult(data=data, provider=self.name, model=getattr(resp, "model", model) or model,
                         input_tokens=in_tok, output_tokens=out_tok)
