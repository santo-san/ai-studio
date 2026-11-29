"""Interface LLMProvider: semua provider mengembalikan objek pydantic tervalidasi."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar

from pydantic import BaseModel

M = TypeVar("M", bound=BaseModel)


class LLMError(RuntimeError):
    pass


class LLMRefusal(LLMError):
    pass


@dataclass
class LLMResult(Generic[M]):
    data: M
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


class LLMProvider(Protocol):
    name: str

    def generate_json(self, *, system: str, prompt: str, schema: type[M],
                      model: str, effort: str = "medium") -> LLMResult[M]: ...


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Ubah schema pydantic agar cocok dengan structured output yang ketat:
    semua properti wajib, additionalProperties=false, tanpa keyword yang tidak didukung."""
    schema = copy.deepcopy(model.model_json_schema())
    unsupported = {"title", "default", "minimum", "maximum", "minItems", "maxItems",
                   "minLength", "maxLength", "exclusiveMinimum", "exclusiveMaximum"}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for k in list(node):
                if k in unsupported:
                    del node[k]
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for k, v in list(node.items()):
                if k == "properties" and isinstance(v, dict):
                    for prop in v.values():  # nama properti bisa "title"; jangan dihapus
                        walk(prop)
                else:
                    walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(schema)
    return schema
