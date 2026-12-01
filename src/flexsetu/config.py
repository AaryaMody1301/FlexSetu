"""Offline inference and loopback-only database configuration."""
from collections.abc import Mapping
import os
from urllib.parse import urlsplit


def validate_mode(env: Mapping[str, str] | None = None) -> str:
    config = os.environ if env is None else env
    mode = config.get("FLEXSETU_MODE", "offline")
    if mode != "offline":
        # Do not echo arbitrary configuration values into logs.
        raise RuntimeError("Phase 1 supports offline mode only; external providers are disabled.")
    return mode


def validate_database_url(url: str) -> str:
    """Reject remote hosts, libpq service indirection and query overrides.

    The original URL is never included in errors because it may contain a password.
    Database.connect also pins hostaddr, preventing inherited PGHOSTADDR overrides.
    """
    message = "Use a postgresql:// URL with an explicit loopback host and database; query options are disabled."
    try:
        parts = urlsplit(url)
        port = parts.port
        if (
            parts.scheme not in {"postgres", "postgresql"}
            or parts.hostname not in {"127.0.0.1", "localhost", "::1"}
            or not parts.path.startswith("/")
            or len(parts.path) < 2
            or "/" in parts.path[1:]
            or "?" in url
            or "#" in url
            or (port is not None and not 1 <= port <= 65535)
        ):
            raise ValueError(message)
    except (TypeError, ValueError):
        raise ValueError(message) from None
    return url
