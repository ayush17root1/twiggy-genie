"""REST & SSE endpoints for Genie chat sessions."""

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from openai import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_current_user_id
from app.commerce.cart import view_cart
from app.commerce.errors import CommerceError
from app.db.models import ChatSession, Message
from app.db.session import get_db
from app.genie.agent import GenieAgent

router = APIRouter(prefix="/api/chat", tags=["genie"])


class ChatMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    voice_lang: str = Field(default="hinglish", max_length=16)
    interrupted: bool = False


def _get_agent(request: Request) -> GenieAgent:
    agent = getattr(request.app.state, "genie_agent", None)
    if agent is None:
        agent = GenieAgent()
        request.app.state.genie_agent = agent
    return agent


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
async def create_chat_session(
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    session = ChatSession(user_id=user_id, state="BROWSING")
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return {"session_id": session.id, "state": session.state}


@router.get("/sessions")
async def list_chat_sessions(
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    rows = list(
        (
            await db.execute(
                select(ChatSession)
                .where(ChatSession.user_id == user_id)
                .order_by(ChatSession.updated_at.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    return {
        "sessions": [
            {
                "session_id": s.id,
                "state": s.state,
                "created_at": s.created_at.isoformat(),
                "updated_at": s.updated_at.isoformat(),
            }
            for s in rows
        ]
    }


@router.get("/sessions/{session_id}")
async def get_chat_session(
    session_id: str,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    session = await db.get(ChatSession, session_id)
    if session is None or session.user_id != user_id:
        raise CommerceError("NOT_FOUND", "Chat session not found.", status_code=404)

    msgs = list(
        (
            await db.execute(
                select(Message)
                .where(Message.session_id == session.id, Message.role.in_(("user", "assistant")))
                .order_by(Message.seq.asc())
            )
        )
        .scalars()
        .all()
    )
    cart = await view_cart(db, user_id)
    return {
        "session_id": session.id,
        "state": session.state,
        "pending_high_value": session.pending_high_value,
        "messages": [
            {
                "role": m.role,
                "content": m.content or "",
                "trace": m.trace or [],
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
            if (m.content or "").strip() or m.trace
        ],
        "cart": cart,
    }


@router.post("/sessions/{session_id}/messages")
async def send_chat_message(
    session_id: str,
    body: ChatMessageRequest,
    request: Request,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    agent = _get_agent(request)
    try:
        res = await agent.run_turn(
            db,
            session_id=session_id,
            user_id=user_id,
            user_message=body.message,
            voice_lang=body.voice_lang,
            interrupted=body.interrupted,
        )
    except RateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="LLM_RATE_LIMITED: Upstream model rate limit hit. Try again shortly.",
        ) from exc
    except APITimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="LLM_TIMEOUT: Upstream model timed out. Try again shortly.",
        ) from exc
    except APIConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="LLM_PROVIDER_ERROR: Could not reach upstream model provider.",
        ) from exc
    except APIStatusError as exc:
        if exc.status_code == 429:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="LLM_RATE_LIMITED: Upstream model rate limit hit. Try again shortly.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"LLM_PROVIDER_ERROR: Upstream status {exc.status_code}.",
        ) from exc
    return {
        "session_id": res.session_id,
        "state": res.state,
        "reply": res.reply,
        "speech_text": res.speech_text,
        "voice_lang": res.voice_lang,
        "trace": res.trace,
        "cart": res.cart,
        "preview": res.preview,
        "order": res.order,
        "tool_calls_count": res.tool_calls_count,
        "usage": res.usage,
    }


@router.post("/sessions/{session_id}/stream")
async def stream_chat_message(
    session_id: str,
    body: ChatMessageRequest,
    request: Request,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> StreamingResponse:
    agent = _get_agent(request)

    async def sse() -> AsyncIterator[str]:
        try:
            async for ev in agent.run_turn_events(
                db,
                session_id=session_id,
                user_id=user_id,
                user_message=body.message,
                voice_lang=body.voice_lang,
                interrupted=body.interrupted,
            ):
                yield f"event: {ev['event']}\ndata: {json.dumps(ev['data'])}\n\n"
        except RateLimitError:
            err = {
                "code": "LLM_RATE_LIMITED",
                "status_code": 429,
                "message": "Upstream model rate limit hit. Try again shortly.",
            }
            yield f"event: error\ndata: {json.dumps(err)}\n\n"
        except APITimeoutError:
            err = {
                "code": "LLM_TIMEOUT",
                "status_code": 504,
                "message": "Upstream model timed out. Try again shortly.",
            }
            yield f"event: error\ndata: {json.dumps(err)}\n\n"
        except APIConnectionError:
            err = {
                "code": "LLM_PROVIDER_ERROR",
                "status_code": 502,
                "message": "Could not reach upstream model provider.",
            }
            yield f"event: error\ndata: {json.dumps(err)}\n\n"
        except APIStatusError as exc:
            is_429 = exc.status_code == 429
            err = {
                "code": "LLM_RATE_LIMITED" if is_429 else "LLM_PROVIDER_ERROR",
                "status_code": 429 if is_429 else 502,
                "message": (
                    "Upstream model rate limit hit. Try again shortly."
                    if is_429
                    else f"Upstream model error (HTTP {exc.status_code})."
                ),
            }
            yield f"event: error\ndata: {json.dumps(err)}\n\n"

    return StreamingResponse(
        sse(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/sessions/{session_id}/confirm")
async def confirm_chat_preview(
    session_id: str,
    request: Request,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    agent = _get_agent(request)
    res = await agent.confirm_pending(db, session_id=session_id, user_id=user_id)
    return {
        "session_id": res.session_id,
        "state": res.state,
        "reply": res.reply,
        "trace": res.trace,
        "cart": res.cart,
        "preview": res.preview,
        "order": res.order,
    }


@router.post("/sessions/{session_id}/cancel")
async def cancel_chat_preview(
    session_id: str,
    request: Request,
    user_id: str = Depends(require_current_user_id),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    agent = _get_agent(request)
    return await agent.cancel_pending(db, session_id=session_id, user_id=user_id)
