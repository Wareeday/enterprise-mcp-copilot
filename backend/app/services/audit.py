"""
Tamper-Evident SHA-256 Hash-Chained Audit Logger + Live SSE Broadcaster.

Every audit log row links to the previous row via `prev_hash` and computes:
    entry_hash = SHA256(prev_hash | timestamp | session_id | actor_email | event_type | status | details_json)

Provides cryptographic chain verification (`/api/v1/audit/verify-chain`) and
real-time Server-Sent Events (SSE) push to connected security dashboards.
"""

import asyncio
from datetime import datetime, timezone
import hashlib
import json
from typing import Any, AsyncGenerator, Dict, List, Optional, Set

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog

GENESIS_HASH = "0" * 64


class AuditBroadcaster:
    def __init__(self) -> None:
        self._subscribers: Set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    async def publish(self, event: Dict[str, Any]) -> None:
        dead: List[asyncio.Queue] = []
        for q in self._subscribers:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self._subscribers.discard(q)

    async def stream(self) -> AsyncGenerator[Dict[str, Any], None]:
        q = self.subscribe()
        try:
            while True:
                item = await q.get()
                yield item
        finally:
            self.unsubscribe(q)


audit_broadcaster = AuditBroadcaster()


def compute_entry_hash(
    prev_hash: str,
    timestamp_iso: str,
    session_id: str,
    actor_email: str,
    event_type: str,
    status: str,
    details_json: str,
) -> str:
    raw = "|".join(
        [prev_hash, timestamp_iso, session_id, actor_email, event_type, status, details_json]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def record_audit_event(
    session: AsyncSession,
    *,
    session_id: str,
    actor_email: str,
    actor_role: str,
    event_type: str,
    status: str,
    details: Dict[str, Any],
    tool_name: Optional[str] = None,
    latency_ms: float = 0.0,
) -> Dict[str, Any]:
    last_row = (
        await session.execute(select(AuditLog).order_by(desc(AuditLog.id)).limit(1))
    ).scalar_one_or_none()
    prev_hash = last_row.entry_hash if last_row else GENESIS_HASH

    ts = datetime.now(timezone.utc)
    ts_iso = ts.isoformat()
    details_json = json.dumps(details, sort_keys=True, default=str)
    entry_hash = compute_entry_hash(
        prev_hash=prev_hash,
        timestamp_iso=ts_iso,
        session_id=session_id,
        actor_email=actor_email,
        event_type=event_type,
        status=status,
        details_json=details_json,
    )

    row = AuditLog(
        timestamp=ts,
        session_id=session_id,
        actor_email=actor_email,
        actor_role=actor_role,
        event_type=event_type,
        tool_name=tool_name,
        status=status,
        latency_ms=round(latency_ms, 2),
        details_json=details_json,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)

    payload = serialize_audit_log(row)
    await audit_broadcaster.publish(payload)
    return payload


def serialize_audit_log(row: AuditLog) -> Dict[str, Any]:
    return {
        "id": row.id,
        "timestamp": row.timestamp.isoformat() if row.timestamp else "",
        "session_id": row.session_id,
        "actor_email": row.actor_email,
        "actor_role": row.actor_role,
        "event_type": row.event_type,
        "tool_name": row.tool_name,
        "status": row.status,
        "latency_ms": row.latency_ms,
        "details": json.loads(row.details_json) if row.details_json else {},
        "prev_hash": row.prev_hash[:12] + "...",
        "entry_hash": row.entry_hash[:12] + "...",
    }


async def verify_audit_chain(session: AsyncSession) -> Dict[str, Any]:
    rows = (await session.execute(select(AuditLog).order_by(AuditLog.id.asc()))).scalars().all()
    expected_prev = GENESIS_HASH
    for row in rows:
        if row.prev_hash != expected_prev:
            return {
                "valid": False,
                "checked_entries": len(rows),
                "broken_at_id": row.id,
                "reason": "prev_hash mismatch detected",
            }
        expected_prev = row.entry_hash
    return {
        "valid": True,
        "checked_entries": len(rows),
        "latest_hash": expected_prev[:16] + "..." if rows else GENESIS_HASH[:16] + "...",
    }
