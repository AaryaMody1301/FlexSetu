"""Fail closed: this phase must never initialize an external provider."""
from collections.abc import Mapping
import os


def validate_mode(env: Mapping[str, str] | None = None) -> str:
    config = os.environ if env is None else env
    mode = config.get("FLEXSETU_MODE", "offline")
    if mode != "offline":
        # Do not echo arbitrary configuration values into logs.
        raise RuntimeError("Phase 0 supports offline mode only; external providers are disabled.")
    return mode
