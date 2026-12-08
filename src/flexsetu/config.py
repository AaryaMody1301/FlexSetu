"""Explicit inference gates and loopback-only database configuration."""
from collections.abc import Mapping
from dataclasses import dataclass, field
import os
from urllib.parse import urlsplit


def validate_mode(env: Mapping[str, str] | None = None) -> str:
    config = os.environ if env is None else env
    mode = config.get("FLEXSETU_MODE", "offline")
    if mode == "developer_free":
        VoiceSettings.from_env(config)
    elif mode != "offline":
        raise RuntimeError("Unsupported mode; offline mode only unless developer_free is explicitly configured.")
    return mode


@dataclass(frozen=True)
class VoiceLimits:
    sessions: int = 2
    session_seconds: int = 180
    idle_seconds: int = 30
    input_audio_bytes: int = 2_000_000
    output_audio_bytes: int = 4_000_000
    turns: int = 12
    tool_calls: int = 20
    contacts: int = 3
    questions_per_customer: int = 2
    connection_attempts: int = 1
    retries: int = 0
    queue_messages: int = 16
    frame_bytes: int = 16_384
    audio_chunk_bytes: int = 6_400
    session_starts: int = 20
    live_starts: int = 3


@dataclass(frozen=True)
class VoiceSettings:
    mode: str = "offline"
    model: str | None = None
    api_key: str | None = field(default=None,repr=False)
    limits: VoiceLimits = field(default_factory=VoiceLimits)

    @classmethod
    def from_env(cls, env: Mapping[str,str] | None = None):
        env=os.environ if env is None else env
        mode=env.get("FLEXSETU_MODE","offline")
        if mode not in {"offline","developer_free"}:
            raise RuntimeError("Unsupported mode; offline mode only unless developer_free is explicitly configured.")
        defaults=VoiceLimits()
        values={}
        for name in defaults.__dataclass_fields__:
            raw=env.get("FLEXSETU_VOICE_"+name.upper())
            try:value=getattr(defaults,name) if raw is None else int(raw)
            except ValueError:raise RuntimeError("Invalid bounded voice configuration.") from None
            if not 0<=value<=getattr(defaults,name) or (value==0 and name!="retries") or (name=="queue_messages" and value<2):
                raise RuntimeError("Invalid bounded voice configuration.")
            values[name]=value
        if mode=="offline":
            return cls(limits=VoiceLimits(**values))
        model=env.get("FLEXSETU_GEMINI_MODEL")
        key=env.get("GEMINI_API_KEY") or env.get("GOOGLE_API_KEY")
        confirmed=all(env.get(name)=="true" for name in (
            "FLEXSETU_LIVE_ENABLED","FLEXSETU_FREE_TIER_CONFIRMED","FLEXSETU_BILLING_DISABLED_CONFIRMED"))
        if not confirmed or model!="gemini-3.8-live" or not key:
            raise RuntimeError("Live access requires verified explicit free-tier configuration; offline mode only until configured.")
        return cls(mode=mode,model=model,api_key=key,limits=VoiceLimits(**values))

    @property
    def live(self):
        return self.mode=="developer_free"

    def provider_enabled(self):
        """Dynamic process kill switch, checked during every live stream."""
        return self.live and os.environ.get("FLEXSETU_LIVE_ENABLED")=="true"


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
