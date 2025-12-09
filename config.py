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
    )

