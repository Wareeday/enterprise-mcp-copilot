"""
Human-in-the-Loop (HITL) Approval Queue API Endpoints.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AuthenticatedUser, get_current_user
from app.db.database import get_db
from app.services.hitl import decide_hitl_request, list_hitl_requests

router = APIRouter(prefix="/api/v1/approvals", tags=["HITL Approvals"])


class ApprovalDecisionRequest(BaseModel):
    approve: bool
    note: str = ""


@router.get("")
async def get_approvals(
    status: Optional[str] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items = await list_hitl_requests(db, status=status)
    return {"count": len(items), "approvals": items}


@router.post("/{approval_id}/decision")
async def post_approval_decision(
    approval_id: str,
    body: ApprovalDecisionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await decide_hitl_request(
        db,
        approval_id=approval_id,
        approver=user,
        approve=body.approve,
        note=body.note,
    )
    if not result.get("ok"):
        code = 403 if "RBAC_DENIED" in result.get("error", "") else 400
        raise HTTPException(status_code=code, detail=result["error"])
    return result
