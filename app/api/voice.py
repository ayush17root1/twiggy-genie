"""Server-side audio transcription fallback for browsers without Web Speech cloud access."""

import base64
import binascii
import logging
from collections.abc import Awaitable, Callable
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.auth.deps import SlidingWindowRateLimiter, require_current_user_id
from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/voice", tags=["voice"])

MAX_AUDIO_BYTES = 2 * 1024 * 1024  # 2 MiB decoded (~2.67 MiB base64 JSON, safe for Vercel)
MIN_AUDIO_BYTES = 128
MAX_TRANSCRIPT_CHARS = 500
VOICE_RATE_LIMIT_PER_MIN = 20

ALLOWED_AUDIO_MIME_TYPES: frozenset[str] = frozenset(
    {
        "audio/webm",
        "audio/mp4",
        "audio/mpeg",
        "audio/mp3",
        "audio/ogg",
        "audio/wav",
        "audio/x-wav",
        "audio/x-m4a",
        "audio/m4a",
        "audio/aac",
    }
)

voice_rate_limiter = SlidingWindowRateLimiter()

VoiceTranscriber = Callable[[bytes, str, str, Settings], Awaitable[str]]


class VoiceTranscribeRequest(BaseModel):
    audio_base64: str = Field(..., min_length=1, max_length=3_000_000)
    mime_type: str = Field(default="audio/webm", min_length=1, max_length=120)
    lang: Literal["en-IN", "hi-IN"] = "en-IN"


def _normalize_mime_type(raw: str) -> str:
    base = raw.split(";", 1)[0].strip().lower()
    if base not in ALLOWED_AUDIO_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"UNSUPPORTED_AUDIO_TYPE: Audio type '{base}' is not supported.",
        )
    if base == "audio/x-wav":
        return "audio/wav"
    if base in ("audio/x-m4a", "audio/m4a"):
        return "audio/mp4"
    if base == "audio/mp3":
        return "audio/mpeg"
    return base


def _decode_audio(raw_b64: str) -> bytes:
    payload = raw_b64.strip()
    if payload.startswith("data:") and "," in payload:
        payload = payload.split(",", 1)[1].strip()
    try:
        audio_bytes = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="INVALID_AUDIO_DATA: Audio could not be decoded.",
        ) from exc
    if len(audio_bytes) < MIN_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="AUDIO_TOO_SHORT: Recording was empty — hold/speak briefly and try again.",
        )
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="AUDIO_TOO_LARGE: Recording exceeded 2 MB — please keep it under 20 seconds.",
        )
    return audio_bytes


def _clean_transcript(text: str) -> str:
    cleaned = " ".join((text or "").replace("\r", " ").replace("\n", " ").split()).strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()
    return cleaned[:MAX_TRANSCRIPT_CHARS]


async def gemini_transcribe_audio(
    audio_bytes: bytes,
    mime_type: str,
    lang: str,
    settings: Settings,
) -> str:
    api_key = settings.gemini_api_key.strip()
    model = settings.gemini_model.strip() or "gemini-2.5-flash"
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="VOICE_UNAVAILABLE: Server speech transcription is not configured.",
        )

    lang_hint = (
        "Hindi or Hinglish (hi-IN)" if lang == "hi-IN" else "Indian English or Hinglish (en-IN)"
    )
    prompt = (
        "Transcribe this short spoken food-ordering clip verbatim as plain text. "
        "Return ONLY the spoken words — no quotes, no labels, no markdown, no commentary. "
        "If the audio is silent or unintelligible, return an empty string. "
        f"Preferred language hint: {lang_hint}."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {
                        "inlineData": {
                            "mimeType": mime_type,
                            "data": base64.b64encode(audio_bytes).decode("ascii"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "maxOutputTokens": 256,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                url,
                headers={"x-goog-api-key": api_key},
                json=payload,
            )
    except httpx.HTTPError as exc:
        logger.warning("Gemini voice transcription network error: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="VOICE_PROVIDER_ERROR: Could not reach speech transcription service.",
        ) from exc

    if resp.status_code == 429:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="VOICE_RATE_LIMITED: Speech transcription rate limit hit. Try again shortly.",
        )
    if resp.status_code >= 400:
        logger.warning("Gemini voice transcription returned HTTP %s", resp.status_code)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"VOICE_PROVIDER_ERROR: Upstream status {resp.status_code}.",
        )

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))
    return _clean_transcript(text)


@router.post("/transcribe")
async def transcribe_voice(
    body: VoiceTranscribeRequest,
    request: Request,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
) -> dict[str, str]:
    if not voice_rate_limiter.check(user_id, limit_per_min=VOICE_RATE_LIMIT_PER_MIN):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="VOICE_RATE_LIMITED: Too many voice requests. Try again in a moment.",
        )

    mime_type = _normalize_mime_type(body.mime_type)
    audio_bytes = _decode_audio(body.audio_base64)

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    transcriber: VoiceTranscriber = (
        getattr(request.app.state, "voice_transcriber", None) or gemini_transcribe_audio
    )
    raw_text = await transcriber(audio_bytes, mime_type, body.lang, settings)
    return {"text": _clean_transcript(raw_text), "provider": "gemini"}
