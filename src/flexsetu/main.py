"""Read-only health and capability endpoints; no business mutations yet."""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from flexsetu import __version__
from flexsetu.config import validate_mode


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.mode = validate_mode()
        yield

    app = FastAPI(title="FlexSetu", version=__version__, lifespan=lifespan)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "flexsetu", "phase": "0", "mode": app.state.mode}

    @app.get("/v1/capabilities")
    def capabilities() -> dict:
        return {
            "phase": 0,
            "mode": app.state.mode,
            "external_provider_calls_enabled": False,
            "business_mutations_enabled": False,
            "gemini_enterprise_connected": False,
            "solver_implemented": False,
            "voice_implemented": False,
        }

    return app


app = create_app()
