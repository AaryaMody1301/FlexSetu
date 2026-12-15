"""Local, read-only Phase 1 API. Imports and holds stay in the trusted CLI."""
from contextlib import asynccontextmanager
import os
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
import psycopg

from flexsetu import __version__
from flexsetu.config import VoiceSettings, validate_mode
from flexsetu.database import Database
from flexsetu.planning_api import CalculationBodyLimit, router
from flexsetu.voice_api import SessionStore, router as voice_router
from flexsetu import workspace

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=10000)]
RecordId = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


def require_database(request: Request) -> Database:
    db = request.app.state.database
    if db is None:
        raise HTTPException(503, "Local database is not configured.")
    return db


DB = Annotated[Database, Depends(require_database)]


def page(db: Database, query: str, params: tuple, limit: int, offset: int) -> dict:
    with db.connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        rows = conn.execute(query, (*params, limit, offset)).fetchall()
        return {"items": rows, "limit": limit, "offset": offset}


def create_app(database: Database | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.mode = validate_mode()
        app.state.voice_store = SessionStore(VoiceSettings.from_env())
        url = os.environ.get("FLEXSETU_DATABASE_URL")
        app.state.database = database if database is not None else (Database(url) if url else None)
        yield

    app = FastAPI(title="FlexSetu", version=__version__, lifespan=lifespan)
    app.add_middleware(CalculationBodyLimit)
    app.include_router(router(require_database))
    app.include_router(voice_router())
    app.include_router(workspace.router)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # Raw validation inputs/context can contain NaN, secrets or large hostile
        # payloads. Return bounded locations/types; do not echo request content.
        return JSONResponse(status_code=422,content={"detail":[
            {"loc":error["loc"],"type":error["type"]}
            for error in exc.errors()[:30]
        ]})

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "flexsetu", "phase": "8", "mode": app.state.mode}

    @app.get("/v1/capabilities")
    def capabilities() -> dict:
        return {
            "phase": 8,
            "offline_showcase_cli_implemented": True,
            "offline_qualification_cli_implemented": True,
            "mode": app.state.mode,
            "database_configured": app.state.database is not None,
            "data_foundation_implemented": True,
            "external_provider_calls_enabled": app.state.voice_store.live_enabled(),
            # Internal CLI stock holds exist, but there are no public write APIs.
            "business_mutations_enabled": False,
            "gemini_enterprise_connected": False,
            "solver_implemented": True,
            "simulation_implemented": True,
            "synthetic_negotiation_targeting_implemented": True,
            "execution_authorization_implemented": True,
            "voice_implemented": True,
            "live_voice_verified": False,
            "demonstration_confirmation_only": True,
            "local_authenticated_workflow_implemented": True,
            "durable_consent_implemented": True,
            "manager_approval_implemented": True,
            "transactional_local_commit_implemented": True,
            "outbox_reconciliation_implemented": True,
            "fairness_objective_implemented": True,
            "workflow_mutation_surface": "authenticated local CLI only",
            "voice_execution_authority": False,
            "real_erp_connected": False,
            "enterprise_preparation_implemented": True,
            "enterprise_hosted_integration_enabled": False,
            "enterprise_hosted_identity_verified": False,
            "phase_5_complete": False,
            "workspace_installed": workspace.installed(),
            "manager_review_file_handoff": True,
            "browser_approval_enabled": False,
            "phase_5_status": "BLOCKED_SPONSORED_ACCESS",
        }

    @app.exception_handler(psycopg.Error)
    async def database_error(request: Request, exc: psycopg.Error):
        # Driver exceptions can include hostnames, credentials or raw SQL.
        return JSONResponse(status_code=503, content={"detail": "Local database unavailable or not migrated."})

    @app.get("/readyz")
    def ready(db: DB) -> dict:
        with db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            migration = conn.execute("SELECT name FROM schema_migrations ORDER BY name DESC LIMIT 1").fetchone()
            if migration is None or migration["name"] != "006_enterprise_scope.sql":
                raise HTTPException(503, "Database migrations are not current.")
        return {"status": "ready", "database": "postgresql", "phase": 8}

    @app.get("/v1/incidents")
    def incidents(db: DB, limit: Limit = 50, offset: Offset = 0) -> dict:
        return page(db, "SELECT * FROM incidents ORDER BY id LIMIT %s OFFSET %s", (), limit, offset)

    @app.get("/v1/incidents/{incident_id}")
    def incident(incident_id: RecordId, db: DB) -> dict:
        with db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            row = conn.execute("SELECT * FROM incidents WHERE id=%s", (incident_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Incident not found.")
            return row

    @app.get("/v1/incidents/{incident_id}/orders")
    def affected_orders(incident_id: RecordId, db: DB, limit: Limit = 50, offset: Offset = 0) -> dict:
        with db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            if conn.execute("SELECT id FROM incidents WHERE id=%s", (incident_id,)).fetchone() is None:
                raise HTTPException(404, "Incident not found.")
            rows = conn.execute(
                """SELECT o.* FROM orders o JOIN incident_orders io ON o.id=io.order_id
                   WHERE io.incident_id=%s ORDER BY o.id LIMIT %s OFFSET %s""",
                (incident_id, limit, offset),
            ).fetchall()
            return {"items": rows, "limit": limit, "offset": offset}

    @app.get("/v1/orders")
    def orders(db: DB, limit: Limit = 50, offset: Offset = 0) -> dict:
        return page(db, "SELECT * FROM orders ORDER BY id LIMIT %s OFFSET %s", (), limit, offset)

    @app.get("/v1/inventory")
    def inventory(db: DB, limit: Limit = 50, offset: Offset = 0) -> dict:
        return page(db, "SELECT * FROM inventory ORDER BY sku_id,warehouse_id LIMIT %s OFFSET %s",
                    (), limit, offset)

    @app.get("/v1/inventory/snapshots")
    def snapshots(db: DB, limit: Limit = 50, offset: Offset = 0) -> dict:
        return page(db, "SELECT * FROM inventory_snapshots ORDER BY id LIMIT %s OFFSET %s",
                    (), limit, offset)

    @app.get("/v1/supply-events")
    def supply_events(db: DB, limit: Limit = 50, offset: Offset = 0) -> dict:
        return page(db, "SELECT * FROM supply_events ORDER BY id LIMIT %s OFFSET %s", (), limit, offset)

    return app


app = create_app()
