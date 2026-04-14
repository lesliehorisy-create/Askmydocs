from __future__ import annotations

import httpx

from backend.config import get_settings

settings = get_settings()


class VoiceService:
    def __init__(self) -> None:
        self.api_key = settings.dashscope_api_key
        self.stt_model = settings.stt_model
        self.tts_model = settings.tts_model
        self.base_url = "https://dashscope.aliyuncs.com/api/v1/services"

    def speech_to_text(self, audio_bytes: bytes, filename: str) -> str:
        if not self.api_key:
            raise RuntimeError("DASHSCOPE_API_KEY is not configured")

        headers = {"Authorization": f"Bearer {self.api_key}"}
        files = {"file": (filename, audio_bytes)}
        data = {"model": self.stt_model}

        with httpx.Client(timeout=60) as client:
            resp = client.post(
                f"{self.base_url}/audio/asr/transcription",
                headers=headers,
                data=data,
                files=files,
            )
            resp.raise_for_status()
            payload = resp.json()
        return payload.get("output", {}).get("text", "")

    def text_to_speech(self, text: str) -> bytes:
        if not self.api_key:
            raise RuntimeError("DASHSCOPE_API_KEY is not configured")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.tts_model,
            "input": {"text": text},
            "parameters": {"format": "mp3"},
        }

        with httpx.Client(timeout=60) as client:
            resp = client.post(f"{self.base_url}/audio/tts", headers=headers, json=payload)
            resp.raise_for_status()
            return resp.content
