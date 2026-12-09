"""
JWT Authentication, password hashing, and built-in enterprise demo personas
so recruiters/reviewers can test all 4 RBAC roles immediately.
"""

from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
import hashlib
import hmac
from typing import Dict, Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.rbac import Role

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    email: str
    full_name: str
    role: Role
    department: str


def _hash_password(password: str, salt: str = "mcp-copilot-salt-v1") -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()


DEMO_USERS: Dict[str, dict] = {
    "viewer@enterprise.ai": {
        "user_id": "usr_viewer_01",
        "email": "viewer@enterprise.ai",
        "full_name": "Sara Al-Harbi",
        "role": Role.VIEWER,
        "department": "Operations Support",
        "password_hash": _hash_password("demo1234"),
    },
    "analyst@enterprise.ai": {
        "user_id": "usr_analyst_02",
        "email": "analyst@enterprise.ai",
        "full_name": "Omar Al-Qahtani",
        "role": Role.ANALYST,
        "department": "BI & Finance Analytics",
        "password_hash": _hash_password("demo1234"),
    },
    "salesops@enterprise.ai": {
        "user_id": "usr_salesops_03",
        "email": "salesops@enterprise.ai",
        "full_name": "Maya Chen",
        "role": Role.SALES_OPS,
        "department": "Revenue Operations",
        "password_hash": _hash_password("demo1234"),
    },
    "admin@enterprise.ai": {
        "user_id": "usr_admin_04",
        "email": "admin@enterprise.ai",
        "full_name": "Warda Masood",
        "role": Role.ADMIN,
        "department": "AI Platform Engineering",
        "password_hash": _hash_password("demo1234"),
    },
}


def verify_credentials(email: str, password: str) -> Optional[AuthenticatedUser]:
    record = DEMO_USERS.get(email.lower().strip())
    if not record:
        return None
    expected = record["password_hash"]
    provided = _hash_password(password)
    if not hmac.compare_digest(expected, provided):
        return None
    return AuthenticatedUser(
        user_id=record["user_id"],
        email=record["email"],
        full_name=record["full_name"],
        role=record["role"],
        department=record["department"],
    )


def create_access_token(user: AuthenticatedUser) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": user.user_id,
        "email": user.email,
        "name": user.full_name,
        "role": user.role.value,
        "dept": user.department,
        "exp": expire,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> AuthenticatedUser:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
        return AuthenticatedUser(
            user_id=payload["sub"],
            email=payload["email"],
            full_name=payload["name"],
            role=Role(payload["role"]),
            department=payload.get("dept", "General"),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired JWT token: {exc}",
        ) from exc


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> AuthenticatedUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token. Login via /api/v1/auth/login or /api/v1/auth/demo-token.",
        )
    return decode_access_token(credentials.credentials)
