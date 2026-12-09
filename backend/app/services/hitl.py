"""
Human-in-the-Loop (HITL) Approval Queue & Execution Resume Service.

Whenever an agent proposes a mutating ERP/CRM MCP tool (e.g., create_invoice_draft,
update_deal_stage, issue_refund_request), execution pauses and creates a persistent
ApprovalRequest. An authorized approver (sales_ops or admin) reviews the exact
JSON payload and either approves (executing the MCP tool atomically) or rejects it.
"""

from datetime import datetime, timezone
import json
import time
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import Role, get_policy
from app.core.security import AuthenticatedUser
from app.db.models import ApprovalRequest
from app.mcp_servers.registry import invoke_mcp_tool
from app.services.audit import record_audit_event


def serialize_approval(req: ApprovalRequest) -> Dict[str, Any]:
    return {
        "id": req.id,
        "session_id": req.session_id,
        "requested_by_email": req.requested_by_email,
        "requested_by_role": req.requested_by_role,
        "tool_name": req.tool_name,
        "tool_arguments": json.loads(req.tool_arguments_json),
        "summary": req.summary,
        "status": req.status,
        "decided_by_email": req.decided_by_email,
        "decision_note": req.decision_note,
        "execution_result": (
            json.loads(req.execution_result_json) if req.execution_result_json else None
        ),
        "created_at": req.created_at.isoformat() if req.created_at else "",
        "decided_at": req.decided_at.isoformat() if req.decided_at else None,
    }


async def create_hitl_request(
    session: AsyncSession,
    *,
    session_id: str,
    user: AuthenticatedUser,
    tool_name: str,
    tool_arguments: Dict[str, Any],
    summary: str,
) -> Dict[str, Any]:
    req_id = f"hitl_{uuid.uuid4().hex[:10]}"
    record = ApprovalRequest(
        id=req_id,
        session_id=session_id,
        requested_by_email=user.email,
        requested_by_role=user.role.value,
        tool_name=tool_name,
        tool_arguments_json=json.dumps(tool_arguments, sort_keys=True),
        summary=summary,
        status="pending",
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)

    await record_audit_event(
        session,
        session_id=session_id,
        actor_email=user.email,
        actor_role=user.role.value,
        event_type="hitl_approval_requested",
        tool_name=tool_name,
        status="pending_hitl",
        details={"approval_id": req_id, "arguments": tool_arguments, "summary": summary},
    )
    return serialize_approval(record)


async def list_hitl_requests(
    session: AsyncSession,
    status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    stmt = select(ApprovalRequest).order_by(desc(ApprovalRequest.created_at)).limit(50)
    if status:
        stmt = stmt.where(ApprovalRequest.status == status)
    rows = (await session.execute(stmt)).scalars().all()
    return [serialize_approval(r) for r in rows]


async def decide_hitl_request(
    session: AsyncSession,
    *,
    approval_id: str,
    approver: AuthenticatedUser,
    approve: bool,
    note: str = "",
) -> Dict[str, Any]:
    policy = get_policy(approver.role)
    if not policy.can_approve_hitl:
        return {
            "ok": False,
            "error": f"RBAC_DENIED: Role '{approver.role.value}' cannot approve or reject HITL actions.",
        }

    req = (
        await session.execute(select(ApprovalRequest).where(ApprovalRequest.id == approval_id))
    ).scalar_one_or_none()
    if not req:
        return {"ok": False, "error": f"Approval request '{approval_id}' not found."}
    if req.status != "pending":
        return {"ok": False, "error": f"Approval request '{approval_id}' is already '{req.status}'."}

    start = time.perf_counter()
    req.decided_by_email = approver.email
    req.decision_note = note or ("Approved by reviewer" if approve else "Rejected by reviewer")
    req.decided_at = datetime.now(timezone.utc)

    if not approve:
        req.status = "rejected"
        await session.commit()
        await record_audit_event(
            session,
            session_id=req.session_id,
            actor_email=approver.email,
            actor_role=approver.role.value,
            event_type="hitl_rejected",
            tool_name=req.tool_name,
            status="blocked",
            latency_ms=(time.perf_counter() - start) * 1000,
            details={"approval_id": req.id, "note": req.decision_note},
        )
        return {"ok": True, "approval": serialize_approval(req)}

    # Approved -> Execute the guarded MCP write tool atomically
    args = json.loads(req.tool_arguments_json)
    exec_result = await invoke_mcp_tool(
        session=session,
        role=approver.role,
        tool_name=req.tool_name,
        arguments=args,
        bypass_hitl_gate=True,
    )
    req.status = "executed" if exec_result.get("ok") else "approved"
    req.execution_result_json = json.dumps(exec_result, default=str)
    await session.commit()
    await session.refresh(req)

    await record_audit_event(
        session,
        session_id=req.session_id,
        actor_email=approver.email,
        actor_role=approver.role.value,
        event_type="hitl_approved_and_executed",
        tool_name=req.tool_name,
        status="ok" if exec_result.get("ok") else "error",
        latency_ms=(time.perf_counter() - start) * 1000,
        details={"approval_id": req.id, "result": exec_result, "note": req.decision_note},
    )
    return {"ok": True, "approval": serialize_approval(req)}
