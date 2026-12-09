"""
Authentication & RBAC Persona Endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.core.rbac import Role, get_policy
from app.core.security import (
    DEMO_USERS,
    AuthenticatedUser,
    create_access_token,
    get_current_user,
    verify_credentials,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Auth & RBAC"])


class LoginRequest(BaseModel):
    email: str
    password: str


class DemoTokenRequest(BaseModel):
    role: Role


@router.post("/login")
async def login(body: LoginRequest):
    user = verify_credentials(body.email, body.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    token = create_access_token(user)
    policy = get_policy(user.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "user_id": user.user_id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role.value,
            "department": user.department,
            "permissions": {
                "allowed_tables": sorted(policy.allowed_tables),
                "allowed_mcp_tools": sorted(policy.allowed_mcp_tools),
                "can_request_writes": policy.can_request_writes,
                "can_approve_hitl": policy.can_approve_hitl,
                "can_view_audit_logs": policy.can_view_audit_logs,
            },
        },
    }


@router.post("/demo-token")
async def issue_demo_token(body: DemoTokenRequest):
    """One-click role switcher for live portfolio demos (Viewer/Analyst/Sales Ops/Admin)."""
    for rec in DEMO_USERS.values():
        if rec["role"] == body.role:
            user = AuthenticatedUser(
                user_id=rec["user_id"],
                email=rec["email"],
                full_name=rec["full_name"],
                role=rec["role"],
                department=rec["department"],
            )
            token = create_access_token(user)
            policy = get_policy(user.role)
            return {
                "access_token": token,
                "token_type": "bearer",
                "user": {
                    "user_id": user.user_id,
                    "email": user.email,
                    "full_name": user.full_name,
                    "role": user.role.value,
                    "department": user.department,
                    "permissions": {
                        "allowed_tables": sorted(policy.allowed_tables),
                        "allowed_mcp_tools": sorted(policy.allowed_mcp_tools),
                        "can_request_writes": policy.can_request_writes,
                        "can_approve_hitl": policy.can_approve_hitl,
                        "can_view_audit_logs": policy.can_view_audit_logs,
                    },
                },
            }
    raise HTTPException(status_code=404, detail="Role not found.")


@router.get("/me")
async def get_me(user: AuthenticatedUser = Depends(get_current_user)):
    policy = get_policy(user.role)
    return {
        "user_id": user.user_id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.value,
        "department": user.department,
        "permissions": {
            "allowed_tables": sorted(policy.allowed_tables),
            "allowed_mcp_tools": sorted(policy.allowed_mcp_tools),
            "can_request_writes": policy.can_request_writes,
            "can_approve_hitl": policy.can_approve_hitl,
            "can_view_audit_logs": policy.can_view_audit_logs,
        },
    }
