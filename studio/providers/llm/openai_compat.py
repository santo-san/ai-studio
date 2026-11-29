"""Provider untuk API yang kompatibel dengan OpenAI Chat Completions (OpenAI, OpenRouter, Groq, dll.)."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from ...config import secret
from .base import LLMError, LLMResult, M, strict_json_schema


class OpenAICompatProvider:
    def __init__(self, name: str, *, base_url: str | None = None, api_key_env: str = "OPENAI_API_KEY",
                 client: Any | None = None, json_schema: bool = True):
        self.name = name
        self.json_schema = json_schema
        if client is None:
            import openai

            key = secret(api_key_env)
            if not key:
                raise LLMError(f"{api_key_env} belum diisi di .env")
            client = openai.OpenAI(api_key=key, base_url=base_url, max_retries=2, timeout=300)
        self.client = client

    def generate_json(self, *, system: str, prompt: str, schema: type[M],
                      model: str, effort: str = "medium") -> LLMResult[M]:
        if self.json_schema:
            fmt = {"type": "json_schema",
                   "json_schema": {"name": schema.__name__, "schema": strict_json_schema(schema), "strict": True}}
        else:  # sebagian server hanya mendukung JSON mode biasa
            fmt = {"type": "json_object"}
            prompt += "\n\nBalas HANYA dengan JSON valid sesuai schema ini:\n" + str(schema.model_json_schema())
        resp = self.client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            response_format=fmt,
        )
        choice = resp.choices[0]
        if getattr(choice, "finish_reason", "") == "length":
            raise LLMError("Output terpotong (length)")
        text = choice.message.content or ""
        if getattr(choice.message, "refusal", None):
            raise LLMError(f"Model menolak: {choice.message.refusal}")
        try:
            data = schema.model_validate_json(text)
        except ValidationError as e:
            raise LLMError(f"JSON tidak valid dari {self.name}: {e}") from e
        u = getattr(resp, "usage", None)
        return LLMResult(data=data, provider=self.name, model=model,
                         input_tokens=int(getattr(u, "prompt_tokens", 0) or 0),
                         output_tokens=int(getattr(u, "completion_tokens", 0) or 0))
