"""Server-side STT fallback (gemini-3.5-flash-lite) and streaming TTS (gemini-3.8-flash-tts)."""

import asyncio
import base64
import binascii
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.auth.deps import SlidingWindowRateLimiter, require_current_user_id
from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/voice", tags=["voice"])

MAX_AUDIO_BYTES = 2 * 1024 * 1024  # 2 MiB decoded (~2.67 MiB base64 JSON, safe for Vercel)
MIN_AUDIO_BYTES = 128
MAX_TRANSCRIPT_CHARS = 500
MAX_TTS_CHARS = 1200
VOICE_RATE_LIMIT_PER_MIN = 20
TTS_RATE_LIMIT_PER_MIN = 40
DEFAULT_TTS_SAMPLE_RATE = 24000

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

ALLOWED_GEMINI_VOICES: frozenset[str] = frozenset(
    {
        "Kore",
        "Puck",
        "Charon",
        "Aoede",
        "Fenrir",
        "Leda",
        "Orus",
        "Zephyr",
    }
)

VoiceLang = Literal["hinglish", "hi-IN", "en-IN"]

voice_rate_limiter = SlidingWindowRateLimiter()
tts_rate_limiter = SlidingWindowRateLimiter()

VoiceTranscriber = Callable[[bytes, str, str, Settings], Awaitable[str]]
VoiceSynthesizer = Callable[[str, str, Settings, str | None], AsyncIterator[tuple[bytes, int]]]


class VoiceTranscribeRequest(BaseModel):
    audio_base64: str = Field(..., min_length=1, max_length=3_000_000)
    mime_type: str = Field(default="audio/webm", min_length=1, max_length=120)
    lang: VoiceLang = "hinglish"


class VoiceSpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_TTS_CHARS)
    lang: VoiceLang = "hinglish"
    voice: str | None = Field(default=None, max_length=64)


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


def _clean_tts_text(text: str) -> str:
    cleaned = " ".join((text or "").replace("\r", " ").replace("\n", " ").split()).strip()
    return cleaned[:MAX_TTS_CHARS]


def _parse_sample_rate(mime_type: str) -> int:
    if "rate=" in mime_type:
        try:
            rate = int(mime_type.split("rate=", 1)[1].split(";", 1)[0].strip())
            if 8000 <= rate <= 48000:
                return rate
        except ValueError:
            pass
    return DEFAULT_TTS_SAMPLE_RATE


async def gemini_transcribe_audio(
    audio_bytes: bytes,
    mime_type: str,
    lang: str,
    settings: Settings,
) -> str:
    api_key = settings.gemini_api_key.strip()
    model = settings.gemini_model.strip() or "gemini-3.5-flash-lite"
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="VOICE_UNAVAILABLE: Server speech transcription is not configured.",
        )

    if lang == "hi-IN":
        lang_hint = "Hindi (hi-IN, Devanagari or Romanized)"
    elif lang == "en-IN":
        lang_hint = "Indian English (en-IN)"
    else:
        lang_hint = "Hinglish — mixed Hindi and Indian English"

    prompt = (
        "Transcribe this short spoken food-ordering clip verbatim as plain text. "
        "Return ONLY the spoken words — no quotes, no labels, no markdown, no commentary. "
        "If the audio is silent, only a cough, background noise, or unintelligible, "
        "return an empty string. "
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

    resp: httpx.Response | None = None
    last_exc: httpx.HTTPError | None = None
    async with httpx.AsyncClient(timeout=12.0) as client:
        for attempt in range(2):
            try:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": api_key},
                    json=payload,
                )
            except httpx.HTTPError as exc:
                last_exc = exc
                logger.warning(
                    "Gemini voice transcription network error (attempt %d): %s",
                    attempt + 1,
                    type(exc).__name__,
                )
                if attempt == 0:
                    await asyncio.sleep(0.25)
                    continue
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="VOICE_PROVIDER_ERROR: Could not reach speech transcription service.",
                ) from exc

            if resp.status_code in (500, 502, 503, 504) and attempt == 0:
                await asyncio.sleep(0.25)
                continue
            break

    if resp is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="VOICE_PROVIDER_ERROR: Could not reach speech transcription service.",
        ) from last_exc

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


async def gemini_stream_tts(
    text: str,
    lang: str,  # noqa: ARG001 - kept in signature for pluggable providers
    settings: Settings,
    voice: str | None = None,
) -> AsyncIterator[tuple[bytes, int]]:
    """Stream raw pcm_s16le audio chunks from Gemini TTS (verbatim text only, no prompt leak)."""
    api_key = settings.gemini_api_key.strip()
    model = settings.gemini_tts_model.strip() or "gemini-3.8-flash-tts"
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TTS_UNAVAILABLE: Server speech synthesis is not configured.",
        )

    chosen_voice = (voice or settings.gemini_tts_voice or "Kore").strip()
    if chosen_voice not in ALLOWED_GEMINI_VOICES:
        chosen_voice = "Kore"

    # IMPORTANT: send ONLY verbatim spoken text — gemini-3.8-flash-tts reads style prefixes aloud.
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
    payload = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {
                        "voiceName": chosen_voice,
                    }
                }
            },
        },
    }

    try:
        async with (
            httpx.AsyncClient(timeout=35.0) as client,
            client.stream(
                "POST",
                url,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=payload,
            ) as resp,
        ):
            if resp.status_code == 429:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="TTS_RATE_LIMITED: Voice synthesis rate limit hit. Try again shortly.",
                )
            if resp.status_code >= 400:
                logger.warning("Gemini TTS returned HTTP %s", resp.status_code)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"TTS_PROVIDER_ERROR: Upstream status {resp.status_code}.",
                )

            sample_rate = DEFAULT_TTS_SAMPLE_RATE
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw:
                    continue
                try:
                    evt = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                for cand in evt.get("candidates") or []:
                    for part in (cand.get("content") or {}).get("parts") or []:
                        inline = part.get("inlineData") or part.get("inline_data")
                        if not isinstance(inline, dict):
                            continue
                        b64_data = inline.get("data")
                        if not b64_data:
                            continue
                        mime_seen = str(inline.get("mimeType") or inline.get("mime_type") or "")
                        sample_rate = _parse_sample_rate(mime_seen)
                        chunk = base64.b64decode(b64_data)
                        if chunk:
                            yield (chunk, sample_rate)
    except httpx.HTTPError as exc:
        logger.warning("Gemini TTS network error: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="TTS_PROVIDER_ERROR: Could not reach speech synthesis service.",
        ) from exc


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


@router.post("/speak")
async def speak_voice(
    body: VoiceSpeakRequest,
    request: Request,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
) -> StreamingResponse:
    if not tts_rate_limiter.check(user_id, limit_per_min=TTS_RATE_LIMIT_PER_MIN):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="TTS_RATE_LIMITED: Too many speech requests. Try again in a moment.",
        )

    clean_text = _clean_tts_text(body.text)
    if not clean_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="EMPTY_TEXT: Nothing to speak.",
        )

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    synthesizer: VoiceSynthesizer = (
        getattr(request.app.state, "voice_synthesizer", None) or gemini_stream_tts
    )
    stream_iter = synthesizer(clean_text, body.lang, settings, body.voice)

    # Pull first chunk before sending headers so 429/502/503 return real HTTP error codes.
    try:
        first_chunk, sample_rate = await anext(stream_iter)
    except StopAsyncIteration as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="TTS_EMPTY_AUDIO: Voice provider returned no audio.",
        ) from exc

    async def pcm_stream() -> AsyncIterator[bytes]:
        yield first_chunk
        async for chunk, _rate in stream_iter:
            if chunk:
                yield chunk

    return StreamingResponse(
        pcm_stream(),
        media_type="application/octet-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
            "X-Audio-Format": "pcm_s16le",
            "X-Audio-Sample-Rate": str(sample_rate),
            "X-Voice-Provider": "gemini",
        },
    )
