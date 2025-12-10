"""AuthKit-backed session handling and RBAC helpers for MCP."""

from __future__ import annotations

import functools
import inspect
from dataclasses import dataclass
from typing import Any, Callable, Coroutine, Optional, Set

from loguru import logger
from workos import WorkOSClient

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import AccessToken, get_access_token

from config import get_settings

settings = get_settings()

# WorkOS client (lazy-initialized below)
workos_client: WorkOSClient | None = None

PermissionCallable = Callable[..., Coroutine[Any, Any, Any]]


@dataclass
class SessionContext:
    """Represents the authenticated caller and their permissions."""

    user_id: str
    email: Optional[str]
    org_id: Optional[str]
    roles: Set[str]
    permissions: Set[str]


def _extract_permissions(claims: dict[str, Any]) -> set[str]:
    """
    Extract permissions from token claims, if present.

    NOTE: For MCP access tokens AuthKit currently does NOT include RBAC
    permissions or custom JWT template fields – those are only present
    in session cookies for web apps. So this will normally be empty for MCP.
    """
    raw_permissions = (
        claims.get("permissions")
        or claims.get("urn:myapp:permissions")  # if you ever add that in web flows
        or []
    )
    if isinstance(raw_permissions, (list, tuple, set)):
        return {str(p) for p in raw_permissions}
    return set()


def _get_workos_client() -> WorkOSClient | None:
    """Lazily create a WorkOS client if credentials are present."""
    global workos_client
    if workos_client:
        return workos_client
    if not settings.workos_api_key:
        logger.info("WORKOS_API_KEY not set; skipping WorkOS RBAC hydration.")
        return None
    try:
        workos_client = WorkOSClient(
            api_key=settings.workos_api_key,
            client_id=settings.workos_client_id,
            base_url=settings.workos_api_base,
        )
    except Exception as exc:
        # Missing client_id or other required config; skip hydration gracefully.
        logger.warning("Failed to initialize WorkOS client: {}", exc)
        return None
    return workos_client


# Role to permission mapping for this app.
# IMPORTANT: these slugs must match the Role "slug" you configured in WorkOS.
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "notes_reader": {"notes:read"},
    "notes_admin": {"notes:read", "notes:write"},
}


def _membership_to_dict(m: Any) -> dict[str, Any]:
    """Best-effort conversion of a WorkOS membership model into a dict."""
    if isinstance(m, dict):
        return m

    # Try common patterns: pydantic/dataclass-like models
    if hasattr(m, "model_dump"):  # pydantic v2
        try:
            return m.model_dump()
        except Exception:
            pass
    if hasattr(m, "dict"):  # pydantic v1
        try:
            return m.dict()
        except Exception:
            pass
    if hasattr(m, "__dict__"):
        return dict(m.__dict__)
    return {"raw": m}
    

async def _hydrate_memberships_and_permissions(
    workos_user_id: str,
    org_id_from_token: Optional[str],
) -> tuple[Optional[str], Optional[str], set[str], set[str]]:
    """
    Hydrate email, org_id, roles, and permissions from WorkOS organization memberships.

    This is the *authoritative* source of roles/permissions for MCP,
    since MCP access tokens do not carry RBAC info or JWT template fields.
    """

    client = _get_workos_client()
    if client is None:
        logger.info("WorkOS client not initialized; skipping RBAC hydration.")
        return None, org_id_from_token, set(), set()

    email: Optional[str] = None
    org_id: Optional[str] = org_id_from_token
    roles: set[str] = set()
    permissions: set[str] = set()

    # 1) Get user profile for email (best-effort)
    try:
        user = client.user_management.get_user(workos_user_id)
        user_dict = _membership_to_dict(user)
        email = user_dict.get("email") or email
        logger.debug("WorkOS user profile loaded for {}: {}", workos_user_id, user_dict)
    except Exception as exc:
        logger.warning("Error fetching WorkOS user profile: {}", exc)

    # 2) List memberships using the official endpoint
    try:
        # Prefer org from token if present, to match selected org in AuthKit
        list_kwargs: dict[str, Any] = {
            "user_id": workos_user_id,
            "limit": 100,
        }
        if org_id_from_token:
            list_kwargs["organization_id"] = org_id_from_token

        resp = client.user_management.list_organization_memberships(**list_kwargs)

        # Handle both dict and typed response
        if isinstance(resp, dict):
            memberships_raw = resp.get("data", [])
        elif hasattr(resp, "data"):
            memberships_raw = resp.data
        else:
            memberships_raw = []

        memberships = [_membership_to_dict(m) for m in memberships_raw]
        logger.info(
            "WorkOS memberships fetched: user=%s org_filter=%s count=%d",
            workos_user_id,
            org_id_from_token,
            len(memberships),
        )
        logger.debug("Memberships raw: {}", memberships)

        # 2a) Pick the relevant membership
        selected_membership: Optional[dict[str, Any]] = None
        if org_id_from_token:
            for m in memberships:
                if m.get("organization_id") == org_id_from_token:
                    selected_membership = m
                    break
        if selected_membership is None and memberships:
            selected_membership = memberships[0]

        if not selected_membership:
            return email, org_id, roles, permissions

        org_id = selected_membership.get("organization_id") or org_id

        # 2b) Extract role slugs from the membership
        # Shapes we handle:
        # - { "role": { "slug": "notes_admin" } }
        # - { "role_slug": "notes_admin" }
        # - { "roles": [ { "slug": "notes_admin" }, ... ] }
        # - { "roles": ["notes_admin", ...] }
        role_obj = selected_membership.get("role")
        if isinstance(role_obj, dict):
            if role_obj.get("slug"):
                roles.add(str(role_obj["slug"]))
            elif role_obj.get("name"):
                roles.add(str(role_obj["name"]))

        if selected_membership.get("role_slug"):
            roles.add(str(selected_membership["role_slug"]))

        raw_roles = selected_membership.get("roles")
        if isinstance(raw_roles, (list, tuple, set)):
            for r in raw_roles:
                if isinstance(r, dict):
                    slug = r.get("slug") or r.get("name")
                    if slug:
                        roles.add(str(slug))
                elif r:
                    roles.add(str(r))

        logger.info("Resolved WorkOS roles for user %s: %s", workos_user_id, roles)

    except Exception as exc:
        logger.warning("Error fetching WorkOS memberships: {}", exc)

    # 3) Map roles to permissions using your local ROLE_PERMISSIONS map
    for role_slug in roles:
        mapped = ROLE_PERMISSIONS.get(role_slug, set())
        if mapped:
            permissions |= mapped

    logger.info(
        "Hydrated RBAC for user %s: org_id=%s roles=%s permissions=%s",
        workos_user_id,
        org_id,
        roles,
        permissions,
    )

    return email, org_id, roles, permissions



async def get_current_session() -> SessionContext:
    """
    Return the current authenticated session derived from the AuthKit access token.

    For MCP:
      * We trust AuthKit for authentication (sub, org_id, etc.)
      * We fetch roles via WorkOS User Management and map them to permissions.
    """

    token: AccessToken | None = get_access_token()
    if token is None:
        raise ToolError("Authentication required")

    claims = token.claims or {}
    logger.info("Auth token claims: {}", claims)

    user_id = claims.get("sub")
    if not user_id:
        raise ToolError("Authentication required")

    # MCP tokens typically have *no* roles or permissions – that's OK.
    token_permissions = _extract_permissions(claims)
    scope_str = claims.get("scope") or ""
    scope_perms = set(scope_str.split()) if scope_str else set()

    token_email = claims.get("email") or claims.get("urn:myapp:email")
    org_id_from_token = claims.get("org_id") or claims.get("urn:myapp:organization_id")

    # Ask WorkOS who this user is and what org role(s) they have
    email, org_id, roles, hydrated_permissions = await _hydrate_memberships_and_permissions(
        str(user_id),
        org_id_from_token=str(org_id_from_token) if org_id_from_token else None,
    )

    # Merge any token-provided permissions/scopes (future-proof),
    # but RBAC is primarily driven by WorkOS roles.
    permissions = set(token_permissions) | set(scope_perms) | hydrated_permissions

    session = SessionContext(
        user_id=str(user_id),
        email=email or token_email,
        org_id=org_id or org_id_from_token,
        roles=roles,
        permissions=permissions,
    )

    logger.info(
        "Built session: user_id={} org_id={} roles={} permissions={}",
        session.user_id,
        session.org_id,
        session.roles,
        session.permissions,
    )

    return session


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
    :class:`SessionContext` will be passed automatically.
    """

    def decorator(func: PermissionCallable) -> PermissionCallable:
        if not inspect.iscoroutinefunction(func):
            raise TypeError("require_permission can only be used with async tool functions.")

        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            session = kwargs.get("session")
            if session is None:
                session = await get_current_session()
            ensure_permission(session, permission)

            # Inject the session if the target function expects it.
            if "session" in inspect.signature(func).parameters:
                kwargs.setdefault("session", session)

            return await func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator
