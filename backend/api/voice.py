from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import StreamingResponse

from backend.dependencies import get_current_user
from backend.error import api_error
from backend.middleware.rate_limit import enforce_rate_limit
from backend.models import User
from backend.schemas import STTResponse, TTSRequest
from backend.services.voice_service import VoiceService

router = APIRouter(prefix="/api/voice", tags=["voice"], dependencies=[Depends(enforce_rate_limit)])

ALLOWED_AUDIO_EXT = {"wav", "mp3", "m4a"}


@router.post("/stt", response_model=STTResponse)
async def stt(
    file: UploadFile = File(...),
    _: User = Depends(get_current_user),
) -> STTResponse:
    ext = (file.filename or "").split(".")[-1].lower()
    if ext not in ALLOWED_AUDIO_EXT:
        raise api_error(status.HTTP_400_BAD_REQUEST, "voice_invalid_format", "Unsupported audio format")

    audio = await file.read()
    text = VoiceService().speech_to_text(audio, file.filename or f"audio.{ext}")
    return STTResponse(text=text)


@router.post("/tts")
def tts(
    payload: TTSRequest,
    _: User = Depends(get_current_user),
):
    audio_bytes = VoiceService().text_to_speech(payload.text)

    def gen():
        chunk_size = 2048
        for i in range(0, len(audio_bytes), chunk_size):
            yield audio_bytes[i : i + chunk_size]

    return StreamingResponse(gen(), media_type="audio/mpeg")
