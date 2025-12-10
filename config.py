"""Configuration loading for the Notes MCP server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import List

from dotenv import load_dotenv

# Load environment variables from a .env file if present.
load_dotenv()


@dataclass
class Settings:
    """Typed settings for server, auth, and database configuration."""

    authkit_domain: str
    base_url: str
    required_scopes: List[str]
    database_url: str
    log_level: str = "INFO"
    mask_error_details: bool = True
    workos_api_key: str | None = None
    workos_api_base: str = "https://api.workos.com"
    workos_client_id: str | None = None


def _get_required_env(name: str) -> str:
    """Fetch a required environment variable or raise a clear error."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Environment variable '{name}' is required.")
    return value


def get_settings() -> Settings:
    """Load configuration from environment variables."""

    required_scopes_raw = os.getenv(
        "FASTMCP_SERVER_AUTH_AUTHKITPROVIDER_REQUIRED_SCOPES", "openid,profile,email"
    )
    required_scopes = [scope.strip() for scope in required_scopes_raw.split(",") if scope.strip()]

    return Settings(
        authkit_domain=_get_required_env("FASTMCP_SERVER_AUTH_AUTHKITPROVIDER_AUTHKIT_DOMAIN"),
        base_url=os.getenv("FASTMCP_SERVER_AUTH_AUTHKITPROVIDER_BASE_URL", "http://localhost:8000"),
        required_scopes=required_scopes,
        database_url=_get_required_env("DATABASE_URL"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        mask_error_details=os.getenv("MASK_ERROR_DETAILS", "true").lower() in {"1", "true", "yes"},
        workos_api_key=os.getenv("WORKOS_API_KEY"),
        workos_api_base=os.getenv("WORKOS_API_BASE", "https://api.workos.com"),
        workos_client_id=os.getenv("WORKOS_CLIENT_ID"),
    )
