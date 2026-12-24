"""Tests for POST /api/voice/transcribe server-side speech fallback."""

import base64

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.voice import (
    MAX_AUDIO_BYTES,
    VOICE_RATE_LIMIT_PER_MIN,
    gemini_transcribe_audio,
    voice_rate_limiter,
)
from app.auth.deps import require_current_user_id
from app.config import Settings
from app.main import create_app


def _make_sample_b64(size: int = 256) -> str:
    return base64.b64encode(b"\x1a\x45\xdf\xa3" + b"\x00" * (size - 4)).decode("ascii")


def _make_app(*, transcriber=None, settings: Settings | None = None):
    cfg = settings or Settings(_env_file=None, app_env="development", gemini_api_key="test-key")
    app = create_app(settings=cfg)
    app.dependency_overrides[require_current_user_id] = lambda: "user_voice_test"
    if transcriber is not None:
        app.state.voice_transcriber = transcriber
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
    payload = {"audio_base64": _make_sample_b64(), "mime_type": "audio/webm", "lang": "en-IN"}
    with TestClient(app) as client:
        for _ in range(VOICE_RATE_LIMIT_PER_MIN):
            assert client.post("/api/voice/transcribe", json=payload).status_code == 200
        blocked = client.post("/api/voice/transcribe", json=payload)
        assert blocked.status_code == 429
        assert "VOICE_RATE_LIMITED" in blocked.json()["detail"]
    voice_rate_limiter.reset()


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

        async def post(self, url: str, headers: dict[str, str], json: dict[str, object]):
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
