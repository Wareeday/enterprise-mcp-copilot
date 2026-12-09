"""
Tamper-Evident Audit Log, Hash-Chain Verification, and Live SSE Stream Endpoints.
"""

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import get_policy
from app.core.security import AuthenticatedUser, decode_access_token, get_current_user
from app.db.database import get_db
from app.db.models import AuditLog
from app.services.audit import audit_broadcaster, serialize_audit_log, verify_audit_chain

router = APIRouter(prefix="/api/v1/audit", tags=["Audit & Telemetry"])


@router.get("/logs")
async def get_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    policy = get_policy(user.role)
    if not policy.can_view_audit_logs:
        raise HTTPException(
            status_code=403,
            detail=f"RBAC_DENIED: Role '{user.role.value}' is not authorized to view audit logs.",
        )

    rows = (
        (await db.execute(select(AuditLog).order_by(desc(AuditLog.id)).limit(limit)))
        .scalars()
        .all()
    )
    return {"count": len(rows), "logs": [serialize_audit_log(r) for r in rows]}


@router.get("/verify-chain")
async def get_verify_chain(
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    policy = get_policy(user.role)
    if not policy.can_view_audit_logs:
        raise HTTPException(
            status_code=403,
            detail=f"RBAC_DENIED: Role '{user.role.value}' cannot verify audit chain.",
        )
    return await verify_audit_chain(db)


@router.get("/stream")
async def stream_audit_logs(
    token: Optional[str] = Query(default=None, description="JWT token for EventSource clients"),
):
    """
    Real-time Server-Sent Events (SSE) stream of enterprise audit events.
    Accepts ?token=<jwt> because browser EventSource API does not support custom headers.
    """
    if not token:
        raise HTTPException(status_code=401, detail="Missing ?token=<jwt> query parameter.")
    user = decode_access_token(token)
    policy = get_policy(user.role)
    if not policy.can_view_audit_logs:
        raise HTTPException(status_code=403, detail="RBAC_DENIED for audit SSE stream.")

    async def event_generator():
        yield f"event: connected\ndata: {json.dumps({'status': 'subscribed', 'role': user.role.value})}\n\n"
        async for entry in audit_broadcaster.stream():
            yield f"event: audit_log\ndata: {json.dumps(entry, default=str)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
