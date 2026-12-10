"""Append-only local customer consent for exact persisted recovery proposals.

Phase 3 session confirmations and hypothetical preferences never enter this
module. A separately provisioned customer credential and an explicit acceptance
of a current, exact read-back challenge are required for each durable record.
"""
from datetime import timedelta
from hashlib import sha256
import json
import secrets
from typing import Annotated

from pydantic import Field, TypeAdapter
from psycopg.types.json import Jsonb

from flexsetu.authorization import authenticate
from flexsetu.database import Database
from flexsetu.errors import Conflict, NotFound
from flexsetu.planning import RecoveryPlan
from flexsetu.schemas import Identifier, UtcTimestamp
from flexsetu.validation import validate_allocations

_ID = TypeAdapter(Identifier)
_HASH = TypeAdapter(Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")])
_TIME = TypeAdapter(UtcTimestamp)


def terms_hash(terms: dict) -> str:
    return sha256(json.dumps(terms, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


def terms_for_plan(plan: RecoveryPlan | dict, order_id: str, base_revision: int) -> dict:
    """Canonical per-customer terms; no other customer's answers or orders.

    Lot and route identity distinguish an otherwise similar alternative; arrival
    is explicitly separate from modeled departure. Unfulfilled units stay visible.
    """
    plan = RecoveryPlan.model_validate(plan.model_dump() if isinstance(plan, RecoveryPlan) else plan)
    if (plan.input_hash != plan.scenario.fingerprint or plan.solver.status not in {"OPTIMAL", "FEASIBLE"}
            or not plan.validation.valid or not validate_allocations(plan.scenario, plan.allocations).valid):
        raise Conflict("Consent requires an independently valid feasible proposal.")
    order = next((o for o in plan.scenario.orders if o.id == order_id), None)
    if order is None:
        raise NotFound("Order is outside the proposal.")
    if type(base_revision) is not int or not 1 <= base_revision <= 2_147_483_646:
        raise ValueError("Invalid base revision.")
    supplies = {s.id: s for s in plan.scenario.supply}
    routes = {r.id: r for r in plan.scenario.routes}
    rows = sorted((a for a in plan.allocations if a.order_id == order_id),
                  key=lambda a: (a.arrival_bucket, a.dispatch_bucket, a.supply_id, a.route_id, a.quantity))
    deliveries = [{
        "quantity": a.quantity,
        "supply_id": a.supply_id,
        "supply_status": supplies[a.supply_id].status,
        "sku": supplies[a.supply_id].sku,
        "origin_warehouse": supplies[a.supply_id].warehouse,
        "destination_warehouse": routes[a.route_id].destination,
        "route_id": a.route_id,
        "dispatch_at": plan.scenario.buckets[a.dispatch_bucket].isoformat(),
        "arrival_at": plan.scenario.buckets[a.arrival_bucket].isoformat(),
    } for a in rows]
    unfulfilled = order.remaining - sum(a.quantity for a in rows)
    if plan.unfulfilled.get(order_id) != unfulfilled:
        raise Conflict("Proposal demand balance is inconsistent.")
    return {
        "schema_version": "exact-consent-v1", "synthetic": True,
        "order_id": order.id, "customer_id": order.customer_id,
        "base_revision": base_revision, "original_quantity": order.quantity,
        "original_due_at": order.original_due_at.isoformat(),
        "previously_delivered": order.delivered, "remaining_quantity": order.remaining,
        "deliveries": deliveries, "unfulfilled_quantity": unfulfilled,
        "execution_effect": "Local reservation and revision only; no actual dispatch or delivery.",
        "future_supply_risk": "Confirmed replenishment can still be delayed or cancelled.",
    }


def _now(conn):
    return conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def _plan(conn, plan_hash: str) -> dict:
    row = conn.execute("SELECT * FROM workflow_plans WHERE plan_hash=%s FOR SHARE", (plan_hash,)).fetchone()
    if row is None:
        raise NotFound("Recovery proposal not found.")
    # Runtime import avoids a module initialization cycle: workflow uses the
    # canonical consent projection when it commits an agreed revision.
    from flexsetu.workflow import plan_identity
    if plan_identity(RecoveryPlan.model_validate(row["payload"])) != plan_hash:
        raise Conflict("Stored recovery proposal identity does not match.")
    return row


def _negotiable(conn, plan_hash: str):
    # Read after taking the plan lock, so a commit that was already in progress
    # cannot leave this operation using the old run-state snapshot after a wait.
    row = conn.execute("SELECT state FROM workflow_runs WHERE plan_hash=%s", (plan_hash,)).fetchone()
    if row is None or row["state"] not in {"AWAITING_APPROVAL", "APPROVED"}:
        raise Conflict("Recovery proposal is not accepting new consent.")


def _order(conn, order_id: str, customer_id: str) -> dict:
    row = conn.execute("SELECT * FROM orders WHERE id=%s FOR UPDATE", (order_id,)).fetchone()
    if row is None or row["customer_id"] != customer_id:
        raise Conflict("Customer is not authorized for this order.")
    return row


def _base(conn, plan_hash: str, order_id: str) -> int:
    row = conn.execute(
        "SELECT base_revision FROM workflow_order_bases WHERE plan_hash=%s AND order_id=%s",
        (plan_hash, order_id),
    ).fetchone()
    if row is None:
        raise Conflict("Order is outside the recovery proposal.")
    head = conn.execute(
        "SELECT max(version) AS version FROM order_revisions WHERE order_id=%s", (order_id,),
    ).fetchone()["version"]
    if row["base_revision"] != head:
        raise Conflict("Order revision is stale; obtain a fresh proposal and consent.")
    return head


def _audit(conn, actor: str, event: str, subject: str, payload: dict):
    conn.execute(
        """INSERT INTO audit_events (actor,event_type,subject_type,subject_id,payload)
           VALUES (%s,%s,'consent',%s,%s)""", (actor, event, subject, Jsonb(payload)),
    )


def _record(conn, consent_id: str) -> dict:
    row = conn.execute(
        """SELECT c.id,c.order_id,c.customer_id,c.order_version,c.terms,c.captured_at,c.expires_at,
                  c.state,c.revoked_at,
                  m.plan_hash,m.terms_hash,m.consent_version,m.principal_id
           FROM consents c JOIN consent_metadata m ON m.consent_id=c.id WHERE c.id=%s""", (consent_id,),
    ).fetchone()
    if row is None:
        raise NotFound("Consent not found.")
    return row


def prepare_consent(db: Database, token: str, plan_hash: str, order_id: str, expires_at) -> dict:
    plan_hash = _HASH.validate_python(plan_hash)
    order_id = _ID.validate_python(order_id)
    expiry = _TIME.validate_python(expires_at)
    with db.connect() as conn, conn.transaction():
        principal = authenticate(conn, token, {"customer"})
        plan = _plan(conn, plan_hash)
        _negotiable(conn, plan_hash)
        original = _order(conn, order_id, principal["customer_id"])
        base = _base(conn, plan_hash, order_id)
        now = _now(conn)
        if not now < expiry <= min(plan["expires_at"], now + timedelta(hours=1)):
            raise Conflict("Consent expiry must be current and within the proposal and one-hour limits.")
        terms = terms_for_plan(plan["payload"], order_id, base)
        if (terms["customer_id"] != principal["customer_id"] or terms["original_quantity"] != original["quantity"]
                or _TIME.validate_python(terms["original_due_at"]) != original["original_due_at"]):
            raise Conflict("Proposal does not match the original customer order.")
        challenge_id = "readback-" + secrets.token_urlsafe(24)
        digest = terms_hash(terms)
        conn.execute(
            """INSERT INTO consent_challenges
               (id,plan_hash,order_id,base_revision,customer_id,principal_id,terms,terms_hash,created_at,expires_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (challenge_id, plan_hash, order_id, base, principal["customer_id"], principal["id"],
             Jsonb(terms), digest, now, expiry),
        )
        _audit(conn, principal["id"], "CONSENT_READBACK_PREPARED", challenge_id,
               {"plan_hash": plan_hash, "order_id": order_id, "terms_hash": digest})
        return {"challenge_id": challenge_id, "plan_hash": plan_hash, "order_id": order_id,
                "base_revision": base, "terms": terms, "terms_hash": digest, "expires_at": expiry,
                "readback": json.dumps(terms, indent=2, sort_keys=True, ensure_ascii=False)}


def confirm_consent(db: Database, token: str, challenge_id: str, digest: str, accepted: bool) -> dict:
    challenge_id = _ID.validate_python(challenge_id)
    digest = _HASH.validate_python(digest)
    if accepted is not True:
        raise Conflict("Explicit acceptance of the exact read-back is required.")
    with db.connect() as conn, conn.transaction():
        principal = authenticate(conn, token, {"customer"})
        # Read immutable scope first, then acquire locks in plan -> order order.
        challenge = conn.execute("SELECT * FROM consent_challenges WHERE id=%s", (challenge_id,)).fetchone()
        if (challenge is None or challenge["principal_id"] != principal["id"]
                or challenge["customer_id"] != principal["customer_id"] or digest != challenge["terms_hash"]):
            raise Conflict("Read-back scope or terms do not match.")
        plan = _plan(conn, challenge["plan_hash"])
        _order(conn, challenge["order_id"], principal["customer_id"])
        previous = conn.execute(
            "SELECT consent_id FROM consent_metadata WHERE challenge_id=%s", (challenge_id,),
        ).fetchone()
        if previous is not None:
            # Historical response only: commit rechecks effective validity later.
            return {**_record(conn, previous["consent_id"]), "replayed": True}
        _negotiable(conn, challenge["plan_hash"])
        base = _base(conn, challenge["plan_hash"], challenge["order_id"])
        now = _now(conn)
        if now >= min(challenge["expires_at"], plan["expires_at"]):
            raise Conflict("Read-back or recovery proposal has expired.")
        expected = terms_for_plan(plan["payload"], challenge["order_id"], base)
        if base != challenge["base_revision"] or terms_hash(expected) != digest or expected != challenge["terms"]:
            raise Conflict("Read-back is stale or inconsistent.")
        last_version = conn.execute(
            "SELECT coalesce(max(consent_version),0) AS version FROM consent_metadata WHERE order_id=%s",
            (challenge["order_id"],),
        ).fetchone()["version"]
        if last_version >= 2_147_483_647:
            raise Conflict("Consent version limit reached; operator intervention is required.")
        version = last_version + 1
        consent_id = "consent-" + secrets.token_urlsafe(24)
        conn.execute(
            """INSERT INTO consents
               (id,order_id,order_version,customer_id,terms,captured_at,expires_at,evidence_ref,state)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'CONFIRMED')""",
            (consent_id, challenge["order_id"], base, principal["customer_id"], Jsonb(expected), now,
             challenge["expires_at"], "explicit-local-readback:" + challenge_id),
        )
        conn.execute(
            """INSERT INTO consent_metadata
               (consent_id,challenge_id,plan_hash,order_id,principal_id,consent_version,terms_hash)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (consent_id, challenge_id, challenge["plan_hash"], challenge["order_id"], principal["id"], version, digest),
        )
        _audit(conn, principal["id"], "CONSENT_CONFIRMED", consent_id,
               {"plan_hash": challenge["plan_hash"], "order_id": challenge["order_id"],
                "terms_hash": digest, "consent_version": version})
        return {**_record(conn, consent_id), "replayed": False}


def revoke_consent(db: Database, token: str, consent_id: str) -> dict:
    consent_id = _ID.validate_python(consent_id)
    with db.connect() as conn, conn.transaction():
        principal = authenticate(conn, token, {"customer"})
        consent = _record(conn, consent_id)
        _order(conn, consent["order_id"], principal["customer_id"])
        row = conn.execute(
            """INSERT INTO consent_revocations (consent_id,principal_id) VALUES (%s,%s)
               ON CONFLICT (consent_id) DO NOTHING RETURNING consent_id""", (consent_id, principal["id"]),
        ).fetchone()
        if row is not None:
            _audit(conn, principal["id"], "CONSENT_REVOKED", consent_id, {"plan_hash": consent["plan_hash"]})
        return {"id": consent_id, "revoked": True, "replayed": row is None}


def valid_consent(conn, consent_id: str, plan_hash: str, order_id: str, now=None) -> dict:
    """Recompute effective validity in the caller's transaction.

    Approval/commit must hold every affected order lock in sorted order before
    calling, which serializes capture, revocation and revision changes. The
    optional `now` is an internal database clock result, never a request field.
    """
    consent_id = _ID.validate_python(consent_id)
    plan_hash = _HASH.validate_python(plan_hash)
    order_id = _ID.validate_python(order_id)
    consent = _record(conn, consent_id)
    principal = conn.execute(
        "SELECT id,role,customer_id,active FROM local_principals WHERE id=%s FOR SHARE",
        (consent["principal_id"],),
    ).fetchone()
    now = _now(conn) if now is None else now
    latest = conn.execute(
        "SELECT max(consent_version) AS version FROM consent_metadata WHERE order_id=%s", (order_id,),
    ).fetchone()["version"]
    revoked = conn.execute("SELECT 1 FROM consent_revocations WHERE consent_id=%s", (consent_id,)).fetchone()
    base = _base(conn, plan_hash, order_id)
    plan = conn.execute("SELECT payload,expires_at FROM workflow_plans WHERE plan_hash=%s", (plan_hash,)).fetchone()
    if (consent["order_id"] != order_id or consent["plan_hash"] != plan_hash
            or principal is None or not principal["active"] or principal["role"] != "customer"
            or principal["customer_id"] != consent["customer_id"] or revoked is not None
            or consent["state"] != "CONFIRMED" or consent["revoked_at"] is not None
            or now >= consent["expires_at"] or latest != consent["consent_version"]
            or base != consent["order_version"] or plan is None or now >= plan["expires_at"]):
        raise Conflict("Consent is stale, revoked, expired or outside the exact proposal scope.")
    expected = terms_for_plan(plan["payload"], order_id, base)
    if expected != consent["terms"] or terms_hash(expected) != consent["terms_hash"]:
        raise Conflict("Consent terms do not match the exact proposal.")
    return consent
