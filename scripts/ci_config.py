"""Buat config/config.yaml untuk GitHub Actions dari config.example.yaml + input workflow (env)."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main(out: Path | None = None) -> Path:
    cfg = yaml.safe_load((ROOT / "config" / "config.example.yaml").read_text(encoding="utf-8"))
    env = os.environ
    tts = env.get("TTS_PROVIDER") or "edge"
    cfg["tts"]["provider"] = tts
    cfg["tts"]["fallback"] = [p for p in ("edge", "espeak") if p != tts]
    if env.get("VOICE_ID") and tts == "elevenlabs":
        cfg["tts"]["elevenlabs"]["voice_id"] = env["VOICE_ID"]
    if env.get("VOICE_ID") and tts == "gemini":
        cfg["tts"]["gemini"]["voice"] = env["VOICE_ID"]
    cfg["tts"]["whisper"] = False  # runner tanpa model whisper; timestamp dari TTS/estimasi
    cfg["visual"]["mode"] = env.get("VISUAL_MODE") or "pexels"
    if not env.get("PEXELS_API_KEY"):
        cfg["visual"]["provider"] = "placeholder"
    if not env.get("GEMINI_API_KEY"):
        # tanpa Gemini: reviewer & cadangan memakai Claude, gambar clay tidak tersedia
        for task in cfg["llm"]["tasks"].values():
            if task.get("provider") == "gemini":
                task["provider"], task["model"] = "anthropic", "claude-opus-5-5"
            task["fallback"] = [f for f in task.get("fallback", []) if f.get("provider") == "anthropic"]
        cfg["visual"]["mode"] = "pexels"
    else:
        for task in cfg["llm"]["tasks"].values():
            task["fallback"] = [f for f in task.get("fallback", []) if not str(f.get("provider", "")).endswith("_cli")]
    cfg["paths"]["data_dir"] = "data"
    cfg["publish"]["mode"] = "draft"
    cfg["publish"]["youtube"] = cfg["publish"]["instagram"] = False
    out = out or ROOT / "config" / "config.yaml"
    out.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False),
                                                 encoding="utf-8")
    print(f"config: tts={tts} visual={cfg['visual']['provider']}/{cfg['visual']['mode']}")
    return out


if __name__ == "__main__":
    main()
