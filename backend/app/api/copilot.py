"""
Copilot Chat & SSE Streaming Endpoints.
"""

import json
import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.graph import run_copilot_stream
from app.core.redis_client import rate_limiter
from app.core.security import AuthenticatedUser, get_current_user
from app.db.database import get_db

router = APIRouter(prefix="/api/v1/copilot", tags=["Copilot"])


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = None


@router.post("/chat")
async def chat_sync(
    body: ChatRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    allowed, remaining = await rate_limiter.check_rate_limit(user.user_id)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Try again shortly.",
        )

    session_id = body.session_id or f"sess_{uuid.uuid4().hex[:10]}"
    events: List[Dict[str, Any]] = []
    final_payload: Dict[str, Any] = {}

    async for ev in run_copilot_stream(
        session=db,
        user=user,
        session_id=session_id,
        user_query=body.message,
    ):
        events.append(ev)
        if ev["event"] == "final_answer":
            final_payload = ev["data"]

    return {
        "session_id": session_id,
        "rate_limit_remaining": remaining,
        "trace": events,
        **final_payload,
    }


@router.post("/chat/stream")
async def chat_stream(
    body: ChatRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    allowed, _ = await rate_limiter.check_rate_limit(user.user_id)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Try again shortly.",
        )

    session_id = body.session_id or f"sess_{uuid.uuid4().hex[:10]}"

    async def event_generator():
        yield f"event: session\ndata: {json.dumps({'session_id': session_id})}\n\n"
        async for ev in run_copilot_stream(
            session=db,
            user=user,
            session_id=session_id,
            user_query=body.message,
        ):
            yield f"event: {ev['event']}\ndata: {json.dumps(ev['data'], default=str)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
