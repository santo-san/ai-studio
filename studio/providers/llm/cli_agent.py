"""Adapter untuk CLI agent yang terpasang di VPS, dipanggil non-interaktif.

Contoh di config:
    llm:
      providers:
        gemini_cli: {type: cli, command: ["gemini", "-p", "{prompt}"]}
        claude_cli: {type: cli, command: ["claude", "-p", "{prompt}"]}

Biaya dicatat 0 karena ditagih lewat langganan masing-masing CLI (kena batas pemakaiannya).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

from pydantic import ValidationError

from .base import LLMError, LLMResult, M


def extract_json(text: str) -> str:
    """Ambil objek JSON terluar dari output CLI (bisa dibungkus ```json atau teks lain)."""
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        return fenced.group(1)
    start = text.find("{")
    if start < 0:
        raise LLMError("Output CLI tidak berisi JSON")
    depth, in_str, esc = 0, False, False
    for i, ch in enumerate(text[start:], start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    raise LLMError("JSON dari CLI tidak lengkap")


class CLIAgentProvider:
    def __init__(self, name: str, command: list[str], timeout: int = 600, runner=subprocess.run):
        self.name = name
        self.command = command
        self.timeout = timeout
        self._run = runner

    def generate_json(self, *, system: str, prompt: str, schema: type[M],
                      model: str, effort: str = "medium") -> LLMResult[M]:
        if self._run is subprocess.run and not shutil.which(self.command[0]):
            raise LLMError(f"CLI '{self.command[0]}' tidak ditemukan di PATH")
        full = (f"{system}\n\n{prompt}\n\nBalas HANYA dengan satu objek JSON valid (tanpa penjelasan) "
                f"yang sesuai JSON Schema berikut:\n{json.dumps(schema.model_json_schema(), ensure_ascii=False)}")
        args = [a.replace("{prompt}", full).replace("{model}", model) for a in self.command]
        proc = self._run(args, capture_output=True, text=True, timeout=self.timeout)
        if proc.returncode != 0:
            raise LLMError(f"{self.name} keluar dengan kode {proc.returncode}: {(proc.stderr or '')[-500:]}")
        try:
            data = schema.model_validate_json(extract_json(proc.stdout))
        except ValidationError as e:
            raise LLMError(f"JSON dari {self.name} tidak valid: {e}") from e
        return LLMResult(data=data, provider=self.name, model=model or self.name)
