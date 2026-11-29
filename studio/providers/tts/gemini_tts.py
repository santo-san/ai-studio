"""Gemini TTS: suara AI yang bisa diarahkan gayanya lewat kalimat (mis. "heboh seperti YouTuber").

.env: GEMINI_API_KEY. Murah dibanding ElevenLabs. Suara bawaan yang cocok untuk gaya heboh: Puck (ceria),
Fenrir (bersemangat). Tidak memberi timestamp kata; pipeline memakai whisper/estimasi.
"""

from __future__ import annotations

import wave
from pathlib import Path

from ...config import secret
from ...models import WordTiming

DEFAULT_STYLE = ("Bacakan dalam bahasa Indonesia dengan gaya narator YouTube yang heboh dan penuh energi: "
                 "tempo cepat, intonasi naik-turun dramatis, penekanan kuat di kata kunci, terdengar antusias "
                 "dan bikin penasaran. Teks:")


class GeminiTTS:
    name = "gemini"

    def __init__(self, model: str = "gemini-2.5-flash-preview-tts", voice: str = "Puck", style: str = DEFAULT_STYLE,
                 client=None):
        self.model = model
        self.voice = voice
        self.style = style
        self._client = client

    def client(self):
        if self._client is None:
            from google import genai
            key = secret("GEMINI_API_KEY")
            if not key:
                raise RuntimeError("GEMINI_API_KEY belum diisi di .env")
            self._client = genai.Client(api_key=key)
        return self._client

    def synthesize(self, text: str, out_wav: Path, *, voice: str, rate: str) -> list[WordTiming]:
        from google.genai import types
        cfg = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.voice))))
        resp = self.client().models.generate_content(model=self.model, contents=f"{self.style}\n{text}", config=cfg)
        try:
            pcm = resp.candidates[0].content.parts[0].inline_data.data
        except (AttributeError, IndexError, TypeError):
            pcm = None
        if not pcm:
            raise RuntimeError("Gemini TTS tidak mengembalikan audio")
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_wav), "wb") as w:  # PCM 16-bit mono 24 kHz
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(pcm)
        return []
