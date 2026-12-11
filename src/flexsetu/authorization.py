"""Locally provisioned, role-scoped credentials for the synthetic Phase 4 CLI.

This is a local credential boundary, not customer identity proofing or public SSO.
Provisioning/revocation are trusted local administrator operations; business
operations authenticate a random bearer against the database on every call.
"""
from hashlib import sha256
import re
import secrets
from typing import Literal

import psycopg
from pydantic import BaseModel, ConfigDict, model_validator

from flexsetu.database import Database
from flexsetu.errors import Conflict
from flexsetu.schemas import Identifier


class PrincipalSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: Identifier
    role: Literal["customer", "planner", "manager", "worker"]
    customer_id: Identifier | None = None

    @model_validator(mode="after")
    def customer_scope(self):
        if (self.role == "customer") != (self.customer_id is not None):
            raise ValueError("Only customer principals require an exact customer scope.")
        return self


def provision_principal(db: Database, principal_id: str, role: str,
                        customer_id: str | None = None) -> str:
    """Return one newly generated credential; callers must store it privately.

    No credential is imported from a request or returned by an ordinary operation.
    Duplicate identities are conflicts, rather than silent credential replacement.
    """
    spec = PrincipalSpec(id=principal_id, role=role, customer_id=customer_id)
    token = "fs4-" + secrets.token_urlsafe(32)
    try:
        with db.connect() as conn, conn.transaction():
            conn.execute(
                "INSERT INTO local_principals (id,role,customer_id,token_hash) VALUES (%s,%s,%s,%s)",
                (spec.id, spec.role, spec.customer_id, sha256(token.encode("ascii")).hexdigest()),
            )
            conn.execute(
                """INSERT INTO audit_events (actor,event_type,subject_type,subject_id,payload)
                   VALUES ('local-administrator','PRINCIPAL_PROVISIONED','principal',%s,
                           jsonb_build_object('role',%s::text))""", (spec.id, spec.role),
            )
    except psycopg.IntegrityError:
        raise Conflict("Principal already exists or customer scope is invalid.") from None
    return token


def authenticate(conn, token: str, roles: set[str] | tuple[str, ...], *, lock: bool = True) -> dict:
    """Authenticate within a transaction, synchronizing credential revocation.

    Tokens are 256-bit random values, not passwords; SHA-256 therefore retains
    their entropy without a password KDF. Raw tokens never enter SQL or audit.
    """
    if not isinstance(token, str) or not re.fullmatch(r"fs4-[A-Za-z0-9_-]{43}", token):
        raise Conflict("Authentication or role not authorized.")
    principal = conn.execute(
        """SELECT id,role,customer_id,active FROM local_principals
           WHERE token_hash=%s""" + (" FOR SHARE" if lock else ""),
        (sha256(token.encode("ascii")).hexdigest(),),
    ).fetchone()
    if principal is None or not principal["active"] or principal["role"] not in roles:
        raise Conflict("Authentication or role not authorized.")
    return principal


def revoke_principal(db: Database, principal_id: str) -> dict:
    """Trusted local administrator kill switch; never an agent or HTTP tool."""
    spec_id = PrincipalSpec(id=principal_id, role="worker").id
    with db.connect() as conn, conn.transaction():
        principal = conn.execute(
            "SELECT id,active FROM local_principals WHERE id=%s FOR UPDATE", (spec_id,),
        ).fetchone()
        if principal is None:
            raise Conflict("Principal not found.")
        if principal["active"]:
            conn.execute("UPDATE local_principals SET active=false WHERE id=%s", (spec_id,))
            conn.execute(
                """INSERT INTO audit_events (actor,event_type,subject_type,subject_id,payload)
                   VALUES ('local-administrator','PRINCIPAL_REVOKED','principal',%s,'{}'::jsonb)""",
                (spec_id,),
            )
        return {"id": spec_id, "active": False}
