"""Strict Multi-Tenant RBAC SecurityContext and validation."""

from enum import Enum
from typing import FrozenSet
from fastapi import Header, HTTPException, status
from pydantic import BaseModel, Field, field_validator


class Role(str, Enum):
    ADMIN = "Admin"
    FINANCE = "Finance"
    ENGINEERING = "Engineering"
    GUEST = "Guest"


VALID_ROLES: FrozenSet[str] = frozenset(r.value for r in Role)
VALID_TENANTS: FrozenSet[str] = frozenset({"acme_corp", "finedge_labs"})


class SecurityContextError(ValueError):
    """Raised when a retrieval or storage call lacks a valid SecurityContext."""


class SecurityContext(BaseModel):
    """Validated tenant + role security context required for all retrieval operations."""

    tenant_id: str = Field(..., min_length=1, description="Tenant identifier")
    role: Role = Field(..., description="Authenticated user role")
    user_id: str = Field(default="demo-user", description="Actor identifier for audit logs")

    model_config = {"frozen": True}

    @field_validator("tenant_id")
    @classmethod
    def validate_tenant_id(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise SecurityContextError("tenant_id cannot be empty")
        return cleaned


def validate_security_context(ctx: SecurityContext | None) -> SecurityContext:
    """Enforce that a validated SecurityContext is present before any retrieval."""
    if ctx is None or not isinstance(ctx, SecurityContext):
        raise SecurityContextError(
            "SecurityContext(tenant_id, role) is required for all retrieval operations."
        )
    if not ctx.tenant_id or not ctx.role:
        raise SecurityContextError("SecurityContext must contain non-empty tenant_id and role.")
    return ctx


async def get_security_context(
    x_tenant_id: str = Header(default="acme_corp", alias="X-Tenant-ID"),
    x_user_role: str = Header(default="Admin", alias="X-User-Role"),
    x_user_id: str = Header(default="recruiter-demo", alias="X-User-ID"),
) -> SecurityContext:
    """FastAPI dependency extracting and validating tenant and role headers."""
    try:
        role_enum = Role(x_user_role)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Invalid role '{x_user_role}'. Must be one of: {sorted(VALID_ROLES)}",
        ) from exc

    if not x_tenant_id.strip():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="X-Tenant-ID header is required.",
        )

    return SecurityContext(
        tenant_id=x_tenant_id.strip(),
        role=role_enum,
        user_id=x_user_id.strip() or "recruiter-demo",
    )
