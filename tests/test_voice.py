"""Tests for /api/voice/transcribe, /api/voice/speak, dual speech output, and barge-in safety."""

import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.voice import (
    MAX_AUDIO_BYTES,
    TTS_RATE_LIMIT_PER_MIN,
    VOICE_RATE_LIMIT_PER_MIN,
    gemini_stream_tts,
    gemini_transcribe_audio,
    tts_rate_limiter,
    voice_rate_limiter,
)
from app.auth.deps import require_current_user_id
from app.config import Settings
from app.genie.agent import (
    _format_order_placed_speech,
    _format_preview_speech,
    _interrupted_confirm_messages,
    _normalize_voice_lang,
    _split_display_and_speech,
)
from app.main import create_app


def _make_sample_b64(size: int = 256) -> str:
    return base64.b64encode(b"\x1a\x45\xdf\xa3" + b"\x00" * (size - 4)).decode("ascii")


def _make_app(*, transcriber=None, synthesizer=None, settings: Settings | None = None):
    cfg = settings or Settings(_env_file=None, app_env="development", gemini_api_key="test-key")
    app = create_app(settings=cfg)
    app.dependency_overrides[require_current_user_id] = lambda: "user_voice_test"
    if transcriber is not None:
        app.state.voice_transcriber = transcriber
    if synthesizer is not None:
        app.state.voice_synthesizer = synthesizer
    return app


def test_transcribe_requires_authentication() -> None:
    app = create_app(settings=Settings(_env_file=None, app_env="development"))
    with TestClient(app) as client:
        resp = client.post(
            "/api/voice/transcribe",
            json={"audio_base64": _make_sample_b64(), "mime_type": "audio/webm", "lang": "en-IN"},
        )
    assert resp.status_code == 401


def test_transcribe_success_strips_data_url_and_codecs() -> None:
    voice_rate_limiter.reset()
    seen: dict[str, object] = {}

    async def fake_transcriber(audio_bytes: bytes, mime_type: str, lang: str, _cfg: Settings):
        seen["size"] = len(audio_bytes)
        seen["mime"] = mime_type
        seen["lang"] = lang
        return '  "Two masala dosa please"  '

    app = _make_app(transcriber=fake_transcriber)
    data_url = f"data:audio/webm;codecs=opus;base64,{_make_sample_b64(300)}"
    with TestClient(app) as client:
        resp = client.post(
            "/api/voice/transcribe",
            json={"audio_base64": data_url, "mime_type": "audio/webm;codecs=opus", "lang": "hi-IN"},
        )
    assert resp.status_code == 200
    assert resp.json() == {"text": "Two masala dosa please", "provider": "gemini"}
    assert seen == {"size": 300, "mime": "audio/webm", "lang": "hi-IN"}


def test_transcribe_rejects_bad_mime_bad_base64_and_size_bounds() -> None:
    voice_rate_limiter.reset()
    app = _make_app()
    with TestClient(app) as client:
        bad_mime = client.post(
            "/api/voice/transcribe",
            json={"audio_base64": _make_sample_b64(), "mime_type": "text/plain"},
        )
        assert bad_mime.status_code == 400
        assert "UNSUPPORTED_AUDIO_TYPE" in bad_mime.json()["detail"]

        bad_b64 = client.post(
            "/api/voice/transcribe",
            json={"audio_base64": "!!!not-base64!!!", "mime_type": "audio/webm"},
        )
        assert bad_b64.status_code == 400
        assert "INVALID_AUDIO_DATA" in bad_b64.json()["detail"]

        too_short = client.post(
            "/api/voice/transcribe",
            json={"audio_base64": _make_sample_b64(32), "mime_type": "audio/webm"},
        )
        assert too_short.status_code == 400
        assert "AUDIO_TOO_SHORT" in too_short.json()["detail"]

        too_big = client.post(
            "/api/voice/transcribe",
            json={
                "audio_base64": base64.b64encode(b"a" * (MAX_AUDIO_BYTES + 1)).decode("ascii"),
                "mime_type": "audio/webm",
            },
        )
        assert too_big.status_code == 413
        assert "AUDIO_TOO_LARGE" in too_big.json()["detail"]


def test_transcribe_rate_limits_per_user() -> None:
    voice_rate_limiter.reset()

    async def fake_transcriber(_audio: bytes, _mime: str, _lang: str, _cfg: Settings) -> str:
        return "paneer tikka"

    app = _make_app(transcriber=fake_transcriber)
    payload = {"audio_base64": _make_sample_b64(), "mime_type": "audio/webm", "lang": "hinglish"}
    with TestClient(app) as client:
        for _ in range(VOICE_RATE_LIMIT_PER_MIN):
            assert client.post("/api/voice/transcribe", json=payload).status_code == 200
        blocked = client.post("/api/voice/transcribe", json=payload)
        assert blocked.status_code == 429
        assert "VOICE_RATE_LIMITED" in blocked.json()["detail"]
    voice_rate_limiter.reset()


def test_speak_requires_auth_streams_pcm_and_rate_limits() -> None:
    unauth_app = create_app(settings=Settings(_env_file=None, app_env="development"))
    with TestClient(unauth_app) as client:
        resp = client.post(
            "/api/voice/speak",
            json={"text": "Hello", "lang": "en-IN"},
        )
        assert resp.status_code == 401

    tts_rate_limiter.reset()

    async def fake_synth(_text: str, _lang: str, _cfg: Settings, _voice: str | None):
        yield (b"\x01\x02\x03\x04", 24000)
        yield (b"\x05\x06\x07\x08", 24000)

    app = _make_app(synthesizer=fake_synth)
    payload = {"text": "आपका order confirm हो गया है।", "lang": "hinglish"}
    with TestClient(app) as client:
        ok = client.post("/api/voice/speak", json=payload)
        assert ok.status_code == 200
        assert ok.content == b"\x01\x02\x03\x04\x05\x06\x07\x08"
        assert ok.headers["x-audio-format"] == "pcm_s16le"
        assert ok.headers["x-audio-sample-rate"] == "24000"
        assert ok.headers["x-voice-provider"] == "gemini"

        for _ in range(TTS_RATE_LIMIT_PER_MIN - 1):
            assert client.post("/api/voice/speak", json=payload).status_code == 200
        blocked = client.post("/api/voice/speak", json=payload)
        assert blocked.status_code == 429
        assert "TTS_RATE_LIMITED" in blocked.json()["detail"]
    tts_rate_limiter.reset()


@pytest.mark.asyncio
async def test_gemini_transcribe_audio_uses_header_key_and_handles_missing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_key_cfg = Settings(_env_file=None, gemini_api_key="")
    with pytest.raises(Exception) as exc_info:
        await gemini_transcribe_audio(b"a" * 200, "audio/webm", "en-IN", no_key_cfg)
    assert getattr(exc_info.value, "status_code", None) == 503

    captured: dict[str, object] = {}

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {
                "candidates": [
                    {"content": {"parts": [{"text": "Ek paneer butter masala aur do naan"}]}}
                ]
            }

    class FakeAsyncClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def aclose(self) -> None:
            return None

        async def post(self, url: str, headers: dict[str, str], json: dict[str, object], **_kwargs):
            captured["url"] = url
            captured["headers"] = headers
            captured["json"] = json
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    cfg = Settings(
        _env_file=None,
        gemini_api_key="  secret-key-123\n",
        gemini_model="gemini-3.5-flash-lite",
    )
    text = await gemini_transcribe_audio(b"x" * 200, "audio/webm", "hi-IN", cfg)
    assert text == "Ek paneer butter masala aur do naan"
    assert "secret-key-123" not in str(captured["url"])
    assert captured["headers"] == {"x-goog-api-key": "secret-key-123"}
    parts = captured["json"]["contents"][0]["parts"]  # type: ignore[index]
    assert parts[1]["inlineData"]["mimeType"] == "audio/webm"


@pytest.mark.asyncio
async def test_gemini_stream_tts_sends_verbatim_text_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    sample_pcm = b"\x00\x01\x02\x03"
    sse_line = "data: " + json.dumps(
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "audio/l16; rate=24000; channels=1",
                                    "data": base64.b64encode(sample_pcm).decode("ascii"),
                                }
                            }
                        ]
                    }
                }
            ]
        }
    )

    class FakeStreamResponse:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def aiter_lines(self):
            yield sse_line

    class FakeAsyncClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def aclose(self) -> None:
            return None

        def stream(
            self,
            _method: str,
            url: str,
            headers: dict[str, str],
            json: dict[str, object],
            **_kwargs,
        ):
            captured["url"] = url
            captured["headers"] = headers
            captured["json"] = json
            return FakeStreamResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    cfg = Settings(
        _env_file=None,
        gemini_api_key="tts-key-999\n",
        gemini_tts_model="gemini-3.8-flash-tts",
        gemini_tts_voice="Kore",
    )
    spoken = "आपका order confirm हो गया है।"
    chunks = [chunk async for chunk in gemini_stream_tts(spoken, "hinglish", cfg, None)]
    assert chunks == [(sample_pcm, 24000)]
    assert "tts-key-999" not in str(captured["url"])
    assert captured["headers"] == {
        "x-goog-api-key": "tts-key-999",
        "Content-Type": "application/json",
    }
    sent_text = captured["json"]["contents"][0]["parts"][0]["text"]  # type: ignore[index]
    # Must send verbatim text only — no style prefix that the TTS model could read aloud.
    assert sent_text == spoken


@pytest.mark.asyncio
async def test_gemini_stream_tts_falls_back_on_429_and_cools_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.voice import _reset_tts_cooldowns

    _reset_tts_cooldowns()
    tried_urls: list[str] = []
    sample_pcm = b"\x11\x22\x33\x44"
    sse_line = "data: " + json.dumps(
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "audio/l16; rate=24000; channels=1",
                                    "data": base64.b64encode(sample_pcm).decode("ascii"),
                                }
                            }
                        ]
                    }
                }
            ]
        }
    )

    class FakeStreamResp:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def aiter_lines(self):
            if self.status_code == 200:
                yield sse_line

    class FakeAsyncClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def aclose(self) -> None:
            return None

        def stream(self, _method: str, url: str, **_kwargs):
            tried_urls.append(url)
            if "gemini-3.8-flash-lite-tts" in url:
                return FakeStreamResp(429)
            return FakeStreamResp(200)

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    cfg = Settings(
        _env_file=None,
        gemini_api_key="key-fallback-test",
        gemini_tts_model="gemini-3.8-flash-lite-tts",
    )

    # First call tries lite-tts (429), falls back immediately to 3.8-flash-tts (200).
    chunks1 = [c async for c in gemini_stream_tts("hello", "en-IN", cfg, None)]
    assert chunks1 == [(sample_pcm, 24000)]
    assert len(tried_urls) == 2
    assert "gemini-3.8-flash-lite-tts" in tried_urls[0]
    assert "gemini-3.8-flash-tts" in tried_urls[1]

    # Second call skips cooled-down lite-tts completely (0 wasted calls).
    tried_urls.clear()
    chunks2 = [c async for c in gemini_stream_tts("hello again", "en-IN", cfg, None)]
    assert chunks2 == [(sample_pcm, 24000)]
    assert len(tried_urls) == 1
    assert "gemini-3.8-flash-tts" in tried_urls[0]
    _reset_tts_cooldowns()


def test_dual_display_and_speech_helpers() -> None:
    raw = (
        "Noted, 2 x Paneer Tikka Masala (`D0123`) — ₹560.\n"
        "[[SPEECH]]जी, दो Paneer Tikka Masala आपके cart में add हो गए हैं। "
        "Total 560 rupees है।[[/SPEECH]]"
    )
    display, speech = _split_display_and_speech(raw)
    assert "[[SPEECH]]" not in display
    assert "D0123" in display
    assert "D0123" not in speech
    assert "आपक" in speech or "आपके" in speech
    assert "Paneer Tikka Masala" in speech

    fb_display, fb_speech = _split_display_and_speech("**Dal Tadka** (`D0001`) — ₹180 | 20 min")
    assert fb_display == "**Dal Tadka** (`D0001`) — ₹180 | 20 min"
    assert "D0001" not in fb_speech
    assert "180 rupees" in fb_speech

    preview = {
        "cart": {"items": [{"quantity": 2, "name": "Paneer Tikka"}]},
        "total": 560,
        "eta_minutes": 25,
        "requires_high_value_confirmation": False,
        "preference_warnings": [],
    }
    assert "560 rupees" in _format_preview_speech(preview, "hinglish")
    assert "560 रुपये" in _format_preview_speech(preview, "hi-IN")
    assert "560 rupees" in _format_preview_speech(preview, "en-IN")
    assert "confirm" in _format_order_placed_speech({"total": 560, "eta_minutes": 25}, "hinglish")
    assert _normalize_voice_lang("hinglish") == "hinglish"
    assert _normalize_voice_lang("hi-IN") == "hi-IN"
    assert _normalize_voice_lang("en-IN") == "en-IN"
    disp, sp = _interrupted_confirm_messages("hinglish")
    assert "did not confirm" in disp.lower()
    assert "confirm नहीं किया" in sp


def test_clean_transcript_strips_silence_hallucinations() -> None:
    from app.api.voice import _clean_transcript

    for junk in (
        "",
        "   ",
        "[SILENCE]",
        "[silence]",
        "silence",
        "No speech detected",
        "background noise",
        "inaudible",
        "...",
        "blank audio",
    ):
        assert _clean_transcript(junk) == "", f"Should strip {junk!r}"
    assert _clean_transcript("  Show me spicy veg under 300  ") == "Show me spicy veg under 300"


def test_resolve_effective_voice_lang_keeps_english_in_english() -> None:
    from app.genie.agent import _resolve_effective_voice_lang

    # Pure English sentences must ALWAYS stay en-IN even when selector is on Hinglish (auto).
    for eng in (
        "Show me spicy vegetarian dishes under 300",
        "Do you have dosa?",
        "Add two paneer tikka to my cart",
        "Give me something light",
        "What is in my cart?",
        "yes",
    ):
        assert _resolve_effective_voice_lang(eng, "hinglish") == "en-IN", eng

    # Mixed Roman Hindi must stay hinglish.
    for hi_en in (
        "mujhe spicy veg under 300 chahiye",
        "ek paneer tikka add kar do",
        "bina peanut kuch dikhao",
        "haan kar do",
    ):
        assert _resolve_effective_voice_lang(hi_en, "hinglish") == "hinglish", hi_en

    # Pure Devanagari Hindi -> hi-IN; explicit overrides respected.
    assert _resolve_effective_voice_lang("मुझे पनीर टिक्का चाहिए", "hinglish") == "hi-IN"
    assert _resolve_effective_voice_lang("kya hai", "en-IN") == "en-IN"
    assert _resolve_effective_voice_lang("hello there", "hi-IN") == "hi-IN"


@pytest.mark.asyncio
async def test_voice_api_failure_paths_return_clean_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi import HTTPException

    from app.api.voice import _reset_tts_cooldowns

    _reset_tts_cooldowns()

    class FailingStreamResp:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def aiter_lines(self):
            if False:
                yield ""

    class FailingAsyncClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def aclose(self) -> None:
            return None

        async def post(self, *_args, **_kwargs):
            raise httpx.ConnectError("upstream down")

        def stream(self, *_args, **_kwargs):
            return FailingStreamResp(429)

    monkeypatch.setattr(httpx, "AsyncClient", FailingAsyncClient)
    cfg = Settings(_env_file=None, gemini_api_key="test-key")

    with pytest.raises(HTTPException) as stt_exc:
        await gemini_transcribe_audio(b"a" * 200, "audio/webm", "en-IN", cfg)
    assert stt_exc.value.status_code == 502
    assert "VOICE_PROVIDER_ERROR" in str(stt_exc.value.detail)

    with pytest.raises(HTTPException) as tts_exc:
        async for _ in gemini_stream_tts("hello", "en-IN", cfg, None):
            pass
    assert tts_exc.value.status_code == 429
    assert "TTS_RATE_LIMITED" in str(tts_exc.value.detail)
    _reset_tts_cooldowns()
