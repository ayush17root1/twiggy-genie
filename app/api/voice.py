"""Server-side STT fallback (gemini-3.5-flash-lite) and streaming TTS (gemini-3.8-flash-tts)."""

import asyncio
import base64
import binascii
import json
import logging
import re
import time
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

# Ordered free-tier TTS fallback chain; rate-limited models cool down for 60s (0ms wasted).
DEFAULT_TTS_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash-lite-tts",
    "gemini-3.8-flash-tts",
    "gemini-3.1-flash-tts-preview",
)
TTS_COOLDOWN_SECONDS = 60.0
_tts_model_cooldown_until: dict[str, float] = {}
_orig_async_client = httpx.AsyncClient
_shared_http_client: httpx.AsyncClient | None = None


def _get_tts_model_chain(primary_model: str) -> list[str]:
    ordered: list[str] = []
    for candidate in (primary_model.strip(), *DEFAULT_TTS_FALLBACK_MODELS):
        if candidate and candidate not in ordered:
            ordered.append(candidate)
    now = time.monotonic()
    active = [m for m in ordered if _tts_model_cooldown_until.get(m, 0.0) <= now]
    return active or ordered


def _reset_tts_cooldowns() -> None:
    _tts_model_cooldown_until.clear()


def _get_keepalive_client() -> tuple[httpx.AsyncClient, bool]:
    """Return a shared keep-alive client in prod; honor monkeypatched httpx.AsyncClient in tests."""
    global _shared_http_client
    if httpx.AsyncClient is not _orig_async_client:
        return httpx.AsyncClient(timeout=20.0), True
    if _shared_http_client is None or _shared_http_client.is_closed:
        _shared_http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=6.0),
            limits=httpx.Limits(max_connections=12, max_keepalive_connections=6),
        )
    return _shared_http_client, False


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


_SILENCE_HALLUCINATION_RE = re.compile(
    r"^(?:\[?\s*(?:silence|no\s+speech|inaudible|background\s+noise|blank\s+audio|music|noise|none|empty)\s*\]?|"
    r"[\s.,!?;:\-…।\"'`]+)$",
    re.IGNORECASE,
)


def _clean_transcript(text: str) -> str:
    cleaned = " ".join((text or "").replace("\r", " ").replace("\n", " ").split()).strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()
    if not cleaned or _SILENCE_HALLUCINATION_RE.match(cleaned):
        return ""
    if "[silence]" in cleaned.lower() or "no speech" in cleaned.lower():
        return ""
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
        lang_hint = "Hindi"
    elif lang == "en-IN":
        lang_hint = "Indian English"
    else:
        lang_hint = "English or Hindi/Hinglish"

    # CRITICAL: Do NOT mention food ordering or example dishes here —
    # priming causes Gemini to hallucinate fake orders like "ek chai order kar do" on silence.
    prompt = (
        "You are a strict verbatim speech transcriber. "
        "Transcribe ONLY clearly audible human speech from this audio clip. "
        "Preserve mixed-language (code-switched) speech verbatim — do not replace "
        "Hindi words with similar-sounding English words or vice versa. "
        "Keep English words in English letters and Hindi words as spoken "
        "(Roman Hinglish or Devanagari). "
        "Do NOT guess, invent, complete, or assume what the speaker might want to say. "
        "If the clip is silent, very quiet, mostly background noise, breathing, a cough, "
        "keyboard/desk clicks, or unintelligible, output EXACTLY: [SILENCE] "
        "Otherwise output ONLY the spoken words with no quotes, labels, or commentary. "
        f"Expected language: {lang_hint}."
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
            "maxOutputTokens": 128,
        },
    }

    resp: httpx.Response | None = None
    last_exc: httpx.HTTPError | None = None
    client, should_close = _get_keepalive_client()
    try:
        for attempt in range(2):
            try:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": api_key},
                    json=payload,
                    timeout=12.0,
                )
            except httpx.HTTPError as exc:
                last_exc = exc
                logger.warning(
                    "Gemini voice transcription network error (attempt %d): %s",
                    attempt + 1,
                    type(exc).__name__,
                )
                if attempt == 0:
                    await asyncio.sleep(0.2)
                    continue
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="VOICE_PROVIDER_ERROR: Could not reach speech transcription service.",
                ) from exc

            if resp.status_code in (500, 502, 503, 504) and attempt == 0:
                await asyncio.sleep(0.2)
                continue
            break
    finally:
        if should_close:
            await client.aclose()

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
    """Stream raw pcm_s16le audio chunks with automatic 429 fallback across Gemini TTS models."""
    api_key = settings.gemini_api_key.strip()
    primary_model = settings.gemini_tts_model.strip() or "gemini-3.8-flash-lite-tts"
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TTS_UNAVAILABLE: Server speech synthesis is not configured.",
        )

    chosen_voice = (voice or settings.gemini_tts_voice or "Kore").strip()
    if chosen_voice not in ALLOWED_GEMINI_VOICES:
        chosen_voice = "Kore"

    # IMPORTANT: send ONLY verbatim spoken text — Gemini TTS models read style prefixes aloud.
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

    models_to_try = _get_tts_model_chain(primary_model)
    last_status = 502
    client, should_close = _get_keepalive_client()
    try:
        for model in models_to_try:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:streamGenerateContent?alt=sse"
            )
            try:
                async with client.stream(
                    "POST",
                    url,
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json=payload,
                    timeout=18.0,
                ) as resp:
                    if resp.status_code == 429:
                        last_status = 429
                        _tts_model_cooldown_until[model] = time.monotonic() + TTS_COOLDOWN_SECONDS
                        logger.warning("Gemini TTS %s hit 429 — cooling down 60s", model)
                        continue
                    if resp.status_code >= 400:
                        last_status = resp.status_code
                        logger.warning("Gemini TTS %s returned HTTP %s", model, resp.status_code)
                        continue

                    sample_rate = DEFAULT_TTS_SAMPLE_RATE
                    yielded_any = False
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
                                mime_seen = str(
                                    inline.get("mimeType") or inline.get("mime_type") or ""
                                )
                                sample_rate = _parse_sample_rate(mime_seen)
                                chunk = base64.b64decode(b64_data)
                                if chunk:
                                    yielded_any = True
                                    yield (chunk, sample_rate)
                    if yielded_any:
                        return
                    logger.warning("Gemini TTS %s returned empty stream — trying next", model)
            except httpx.HTTPError as exc:
                last_status = 502
                logger.warning("Gemini TTS %s network error: %s", model, type(exc).__name__)
                continue
    finally:
        if should_close:
            await client.aclose()

    if last_status == 429:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="TTS_RATE_LIMITED: All voice synthesis models hit rate limits. Try shortly.",
        )
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"TTS_PROVIDER_ERROR: Upstream status {last_status}.",
    )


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
