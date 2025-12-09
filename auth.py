"""AuthKit-backed session handling and RBAC helpers."""

from __future__ import annotations

import functools
import inspect
from dataclasses import dataclass
from typing import Any, Callable, Coroutine, Optional

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import AccessToken, get_access_token

PermissionCallable = Callable[..., Coroutine[Any, Any, Any]]


@dataclass
class SessionContext:
    """Represents the authenticated caller and their permissions."""

    user_id: str
    email: Optional[str]
    org_id: Optional[str]
    role: Optional[str]
    permissions: set[str]


def _extract_permissions(claims: dict[str, Any]) -> set[str]:
    raw_permissions = claims.get("permissions") or []
    if isinstance(raw_permissions, (list, tuple, set)):
        return {str(p) for p in raw_permissions}
    return set()


def get_current_session() -> SessionContext:
    """
    Return the current authenticated session derived from the AuthKit access token.

    Raises:
        ToolError: if no token is present or required claims are missing.
    """

    token: AccessToken | None = get_access_token()
    if token is None:
        raise ToolError("Authentication required")

    claims = token.claims or {}
    user_id = claims.get("sub")
    if not user_id:
        raise ToolError("Authentication required")

    return SessionContext(
        user_id=str(user_id),
        email=claims.get("email"),
        org_id=claims.get("org_id"),
        role=claims.get("role"),
        permissions=_extract_permissions(claims),
    )


def has_permission(session: SessionContext, permission: str) -> bool:
    """Return True if the session contains the given permission slug."""

    return permission in session.permissions


def ensure_permission(session: SessionContext, permission: str) -> None:
    """Raise a ToolError if the permission is not present."""

    if not has_permission(session, permission):
        raise ToolError(f"Access denied: Missing required permission '{permission}'")


def require_permission(permission: str) -> Callable[[PermissionCallable], PermissionCallable]:
    """
    Decorator to enforce a permission on async tools.

    If the wrapped function accepts a ``session`` keyword argument, the current
    SessionContext will be injected automatically.
    """

    def decorator(func: PermissionCallable) -> PermissionCallable:
        if not inspect.iscoroutinefunction(func):
            raise TypeError("require_permission can only be used with async tool functions.")

        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            session = get_current_session()
            ensure_permission(session, permission)

            # Inject the session if the target function expects it.
            if "session" in inspect.signature(func).parameters:
                kwargs.setdefault("session", session)

            return await func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator
