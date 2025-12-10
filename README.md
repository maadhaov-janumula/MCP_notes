# Notes MCP Server (FastMCP + WorkOS AuthKit)

A production-ready Model Context Protocol (MCP) server for personal notes. Authentication and authorization are handled via WorkOS AuthKit using FastMCP's `AuthKitProvider`, with RBAC enforced from JWT `permissions` claims.

## Architecture

```
MCP Client (ChatGPT, etc)
        │
        ├─ OAuth 2.1 via AuthKitProvider (dynamic client registration, JWKS, token validation)
        │
FastMCP HTTP transport (/mcp JSON-RPC)
        │
        └─ Notes tools -> SQLite (async SQLAlchemy)
```

- Source of truth for identity/RBAC: **WorkOS AuthKit** (roles + permissions in access token).
- Local DB only stores users (by `sub`) and their notes.

## Roles & Permissions

| Role           | Permissions               | Tools Allowed                                      |
| -------------- | ------------------------- | -------------------------------------------------- |
| `notes_reader` | `notes:read`              | `list_notes`, `get_note`                           |
| `notes_admin`  | `notes:read`, `notes:write` | All tools (`list_notes`, `get_note`, `create_note`, `update_note`, `delete_note`) |

Ownership: every tool filters by `sub` → local `owner_user_id`. Accessing another user’s note raises `ToolError("Access denied: You do not own this note")`.

## Prerequisites

- Python 3.11+
- WorkOS project with AuthKit enabled and MCP Dynamic Client Registration

## Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Configure WorkOS/AuthKit:
   - Enable AuthKit with OAuth 2.1 + Dynamic Client Registration (MCP).
   - Note your AuthKit domain (e.g., `https://your-project-12345.authkit.app`).
   - Define permissions: `notes:read`, `notes:write`.
   - Define roles:
     - `notes_reader` → `notes:read`
     - `notes_admin` → `notes:read`, `notes:write`
   - Ensure access tokens include `sub`, `permissions`, optional `role`, `org_id`, and `email`.
3. Environment:
   - Copy `.env.example` to `.env` and fill in values.
   - Key vars:
     - `FASTMCP_SERVER_AUTH=fastmcp.server.auth.providers.workos.AuthKitProvider`
- `FASTMCP_SERVER_AUTH_AUTHKITPROVIDER_AUTHKIT_DOMAIN`
- `FASTMCP_SERVER_AUTH_AUTHKITPROVIDER_BASE_URL`
- `FASTMCP_SERVER_AUTH_AUTHKITPROVIDER_REQUIRED_SCOPES`
- `DATABASE_URL`
- `WORKOS_API_KEY` (for RBAC hydration via WorkOS User Management/RBAC APIs)
- `WORKOS_API_BASE` (optional, defaults to https://api.workos.com)

### RBAC / WorkOS

Permissions are derived from WorkOS organization memberships and their role slugs (`notes_reader`, `notes_admin`). The server uses `WORKOS_API_KEY` to call WorkOS User Management `list_organization_memberships(user_id=...)`, maps roles via the internal `ROLE_PERMISSIONS`, and enforces `notes:read`/`notes:write` in tools. AuthKit MCP tokens currently do not carry permissions, so hydration from WorkOS is required.
4. Database initialization:
   - Tables are created automatically on startup (`init_db()` runs during load).

## Running

Start the MCP server over HTTP transport:

```bash
fastmcp run main.py --transport http --port 8000
```

- The server exposes MCP JSON-RPC at `http://localhost:8000/mcp`.
- AuthKitProvider advertises OAuth metadata; MCP clients perform OAuth via AuthKit.

## Tools

- `list_notes` — requires `notes:read`; returns caller’s notes.
- `get_note(note_id)` — requires `notes:read`; ownership enforced.
- `create_note(title, body)` — requires `notes:write`; creates caller-owned note.
- `update_note(note_id, body)` — requires `notes:write`; ownership enforced.
- `delete_note(note_id)` — requires `notes:write`; ownership enforced.

## Example MCP Client (Python)

```python
import asyncio
from fastmcp import Client


async def main():
    client = Client("http://localhost:8000/mcp", auth="oauth")
    await client.authenticate()  # triggers AuthKit OAuth flow

    print(await client.call_tool("list_notes"))
    note = await client.call_tool("create_note", {"title": "Hello", "body": "World"})
    fetched = await client.call_tool("get_note", {"note_id": note["id"]})
    print(fetched)

asyncio.run(main())
```

## RBAC Test Flows

- **Reader attempting write**: `create_note` → `ToolError: Access denied: Missing required permission 'notes:write'`.
- **Admin**: can create/update/delete; still limited to own notes.
- **Cross-user access**: requesting another user’s note → `ToolError: Access denied: You do not own this note`.

## Troubleshooting

- Misconfigured AuthKit domain/base URL → token validation or metadata errors; verify `.env`.
- Missing `FASTMCP_SERVER_AUTH` → auth not active; ensure environment variable is set.
- Empty database file → ensure the server starts once (tables auto-create).
- Token missing permissions → expect `Access denied` `ToolError` responses.
