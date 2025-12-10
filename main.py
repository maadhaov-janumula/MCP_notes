"""FastMCP Notes server secured by WorkOS AuthKit with RBAC."""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from typing import List

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth.providers.workos import AuthKitProvider
from loguru import logger

from auth import SessionContext, get_current_session, require_permission
from config import get_settings
from database import (
    create_note_for_user,
    delete_note_for_user,
    get_note_by_id,
    get_note_for_user,
    get_notes_for_user,
    get_or_create_user,
    get_user_by_workos_id,
    init_db,
    update_note_for_user,
)
from models import NoteOut

settings = get_settings()

# Configure logging early.
logger.remove()
logger.add(sys.stderr, level=settings.log_level)

@asynccontextmanager
async def lifespan(server: FastMCP):  # type: ignore[override]
    """Run startup/shutdown tasks for the server."""

    # Initialize DB schema on startup.
    await init_db()
    yield


# AuthKitProvider handles OAuth metadata and token validation for MCP clients.
try:
    auth_provider = AuthKitProvider(
        authkit_domain=settings.authkit_domain,
        base_url=settings.base_url,
        required_scopes=settings.required_scopes,
    )
except TypeError:
    # Fallback for older AuthKitProvider signatures that may not accept required_scopes.
    auth_provider = AuthKitProvider(
        authkit_domain=settings.authkit_domain,
        base_url=settings.base_url,
    )

mcp = FastMCP(
    name="Notes MCP Server",
    auth=auth_provider,
    mask_error_details=settings.mask_error_details,
    lifespan=lifespan,
)


async def _resolve_local_user(session: SessionContext):
    """Fetch or create the local DB user mapped to the WorkOS subject."""

    user = await get_user_by_workos_id(session.user_id)
    if user:
        return user
    return await get_or_create_user(session.user_id, email=session.email)


@mcp.tool
@require_permission("notes:read")
async def list_notes(session: SessionContext | None = None) -> List[NoteOut]:
    """
    List all notes belonging to the authenticated user.

    Permission: ``notes:read``
    """

    session = session or await get_current_session()
    user = await get_user_by_workos_id(session.user_id)
    if user is None:
        return []

    notes = await get_notes_for_user(user.id)
    return [NoteOut.model_validate(note) for note in notes]


@mcp.tool
@require_permission("notes:read")
async def get_note(note_id: int, session: SessionContext | None = None) -> NoteOut:
    """
    Retrieve a single note owned by the authenticated user.

    Permission: ``notes:read``
    """

    session = session or await get_current_session()
    user = await get_user_by_workos_id(session.user_id)
    if user is None:
        raise ToolError("Note not found")

    note = await get_note_for_user(note_id, user.id)
    if note:
        return NoteOut.model_validate(note)

    # Differentiate between missing note and ownership violation.
    existing = await get_note_by_id(note_id)
    if existing:
        raise ToolError("Access denied: You do not own this note")
    raise ToolError("Note not found")


@mcp.tool
@require_permission("notes:write")
async def create_note(
    title: str, body: str, session: SessionContext | None = None
) -> NoteOut:
    """
    Create a note owned by the authenticated user.

    Permission: ``notes:write``
    """

    session = session or await get_current_session()
    if not title.strip():
        raise ToolError("Title cannot be empty")
    if not body.strip():
        raise ToolError("Body cannot be empty")

    user = await _resolve_local_user(session)
    note = await create_note_for_user(user.id, title=title.strip(), body=body)
    return NoteOut.model_validate(note)


@mcp.tool
@require_permission("notes:write")
async def update_note(
    note_id: int, body: str, session: SessionContext | None = None
) -> NoteOut:
    """
    Update the body of a note owned by the authenticated user.

    Permission: ``notes:write``
    """

    session = session or await get_current_session()
    if not body.strip():
        raise ToolError("Body cannot be empty")

    user = await get_user_by_workos_id(session.user_id)
    if user is None:
        raise ToolError("Note not found")

    note = await update_note_for_user(note_id, user.id, body=body)
    if note:
        return NoteOut.model_validate(note)

    existing = await get_note_by_id(note_id)
    if existing:
        raise ToolError("Access denied: You do not own this note")
    raise ToolError("Note not found")


@mcp.tool
@require_permission("notes:write")
async def delete_note(
    note_id: int, session: SessionContext | None = None
) -> dict[str, int | str]:
    """
    Delete a note owned by the authenticated user.

    Permission: ``notes:write``
    """

    session = session or await get_current_session()
    user = await get_user_by_workos_id(session.user_id)
    if user is None:
        raise ToolError("Note not found")

    deleted = await delete_note_for_user(note_id, user.id)
    if not deleted:
        existing = await get_note_by_id(note_id)
        if existing:
            raise ToolError("Access denied: You do not own this note")
        raise ToolError("Note not found")

    return {"status": "deleted", "note_id": note_id}
