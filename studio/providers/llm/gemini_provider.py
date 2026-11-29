"""Gemini via Google GenAI SDK dengan output JSON terstruktur."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from ...config import secret
from .base import LLMError, LLMResult, M


class GeminiProvider:
    name = "gemini"

    def __init__(self, client: Any | None = None):
        if client is None:
            from google import genai

            key = secret("GEMINI_API_KEY")
            if not key:
                raise LLMError("GEMINI_API_KEY belum diisi di .env")
            client = genai.Client(api_key=key)
        self.client = client

    def generate_json(self, *, system: str, prompt: str, schema: type[M],
                      model: str, effort: str = "medium") -> LLMResult[M]:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
            temperature=0.4,
        )
        resp = self.client.models.generate_content(model=model, contents=prompt, config=cfg)
        text = getattr(resp, "text", None)
        if not text:
            reason = None
            cands = getattr(resp, "candidates", None) or []
            if cands:
                reason = getattr(cands[0], "finish_reason", None)
            raise LLMError(f"Gemini tidak mengembalikan teks (finish_reason={reason})")
        try:
            data = schema.model_validate_json(text)
        except ValidationError as e:
            raise LLMError(f"JSON dari Gemini tidak valid: {e}") from e
        u = getattr(resp, "usage_metadata", None)
        in_tok = int(getattr(u, "prompt_token_count", 0) or 0)
        out_tok = int(getattr(u, "candidates_token_count", 0) or 0) + int(getattr(u, "thoughts_token_count", 0) or 0)
        return LLMResult(data=data, provider=self.name, model=model, input_tokens=in_tok, output_tokens=out_tok)
