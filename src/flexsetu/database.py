"""Small PostgreSQL boundary with explicit, checksummed SQL migrations."""
from dataclasses import dataclass, field
from hashlib import sha256
from importlib.resources import files
import re
from urllib.parse import urlsplit

import psycopg
from psycopg.rows import dict_row

from flexsetu.config import validate_database_url
from flexsetu.errors import MigrationError


@dataclass(frozen=True)
class Database:
    url: str = field(repr=False)
    schema: str = "public"

    def __post_init__(self) -> None:
        validate_database_url(self.url)
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", self.schema):
            raise ValueError("Invalid database schema name.")

    def connect(self) -> psycopg.Connection:
        """Each operation owns its connection; no shared concurrent sessions.

        The schema is a validated local configuration value, not an HTTP input.
        Explicit options override ambient PGOPTIONS; there is no public fallback
        in the search path when tests use an isolated schema.
        """
        host = "::1" if urlsplit(self.url).hostname == "::1" else "127.0.0.1"
        connection = psycopg.connect(
            self.url,
            hostaddr=host,
            autocommit=True,
            connect_timeout=5,
            application_name="flexsetu-phase1",
            options=(f"-c search_path={self.schema} -c timezone=UTC "
                     "-c statement_timeout=10000 -c lock_timeout=5000 "
                     "-c idle_in_transaction_session_timeout=15000"),
            row_factory=dict_row,
        )
        # Aggregate reads after a lock wait must see the winner's committed holds.
        connection.isolation_level = psycopg.IsolationLevel.READ_COMMITTED
        return connection

    def migrate(self) -> list[str]:
        """Apply missing migrations atomically; do not silently rewrite history."""
        resources = sorted(
            (p for p in files("flexsetu").joinpath("migrations").iterdir()
             if re.fullmatch(r"\d{3}_[a-z0-9_]+\.sql", p.name)),
            key=lambda p: p.name,
        )
        if not resources:
            raise MigrationError("No packaged database migrations found.")
        with self.connect() as conn, conn.transaction():
            # Schema-scoped lock also serializes creation of the migration ledger.
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(current_database()), hashtext(%s))",
                         ("flexsetu-migrations:" + self.schema,))
            conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                name text PRIMARY KEY, checksum text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now())""")
            applied = {row["name"]: row["checksum"] for row in
                       conn.execute("SELECT name, checksum FROM schema_migrations").fetchall()}
            if set(applied) - {p.name for p in resources}:
                raise MigrationError("Database contains migrations unknown to this application version.")
            completed = []
            for resource in resources:
                body = resource.read_text(encoding="utf-8")
                checksum = sha256(body.encode("utf-8")).hexdigest()
                if resource.name in applied:
                    if applied[resource.name] != checksum:
                        raise MigrationError("Applied migration checksum has changed; restore the original migration.")
                    continue
                conn.execute(body, prepare=False)
                conn.execute("INSERT INTO schema_migrations (name, checksum) VALUES (%s, %s)",
                             (resource.name, checksum))
                completed.append(resource.name)
            return completed
