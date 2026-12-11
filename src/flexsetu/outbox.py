"""Bounded local outbox, uncertain-outcome reconciliation and a synthetic ERP.

Only an authenticated worker invokes these Python/CLI operations. No network
connector or agent mutation tool is supplied. Local atomic commitment and an ERP
accepting its command are separate facts; neither means a customer received stock.
"""
from collections.abc import Sequence
from datetime import timedelta
from hashlib import sha256
import json
import re
from secrets import token_urlsafe
from threading import Lock

from psycopg.types.json import Jsonb

from flexsetu.authorization import authenticate
from flexsetu.database import Database
from flexsetu.errors import Conflict, NotFound


class TransientERPError(RuntimeError):
    """Known rejection, safe to retry within the same bounded event identity."""


class PermanentERPError(RuntimeError):
    """Known rejection requiring escalation."""


class AmbiguousERPError(RuntimeError):
    """Whether the command was accepted is unknown. Do not blindly resend."""


def _bounded(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("Invalid bounded outbox configuration.")
    return value


def _event_id(value):
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value) is None:
        raise ValueError("Invalid outbox event reference.")
    return value


def _payload_hash(payload):
    if not isinstance(payload, dict):
        raise ValueError("Invalid outbox payload.")
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(body.encode("utf-8")) > 262144:
        raise ValueError("Outbox payload size limit exceeded.")
    return sha256(body.encode("utf-8")).hexdigest()


class SimulatedERP:
    """Durable idempotent *simulated* acceptance on a separate DB transaction.

    Scripted failures are test/demo controls, not an ERP integration. Timeout
    scripts deliberately conceal whether acceptance occurred; lookup establishes
    that fact from this synthetic inbox. The script never controls lookup truth.
    """
    name = "simulated_erp"
    _outcomes = {"accept", "transient", "permanent", "timeout_before", "timeout_after", "unknown"}

    def __init__(self, db: Database, outcomes: Sequence[str] = (), *, lookup_available: bool = True):
        if (isinstance(outcomes, (str, bytes)) or len(outcomes) > 32
                or any(x not in self._outcomes for x in outcomes) or type(lookup_available) is not bool):
            raise ValueError("Invalid simulated ERP script.")
        self.db = db
        self.outcomes = tuple(outcomes)
        self.lookup_available = lookup_available
        self._position = 0
        self._lock = Lock()

    def send(self, event_id: str, payload: dict) -> str:
        _event_id(event_id)
        fingerprint = _payload_hash(payload)
        with self._lock:
            outcome = self.outcomes[self._position] if self._position < len(self.outcomes) else "accept"
            self._position += 1
        if outcome == "transient":
            raise TransientERPError("SIMULATED_REJECTION")
        if outcome == "permanent":
            raise PermanentERPError("SIMULATED_REJECTION")
        if outcome in {"timeout_before", "unknown"}:
            raise AmbiguousERPError("SIMULATED_UNCERTAINTY")
        with self.db.connect() as conn, conn.transaction():
            conn.execute("""INSERT INTO simulated_erp_inbox(event_id,payload_hash,payload)
                VALUES (%s,%s,%s) ON CONFLICT(event_id) DO NOTHING""",
                (event_id, fingerprint, Jsonb(payload)))
            previous = conn.execute("SELECT payload_hash FROM simulated_erp_inbox WHERE event_id=%s",
                                    (event_id,)).fetchone()
            if previous["payload_hash"] != fingerprint:
                raise PermanentERPError("SIMULATED_CONTENT_CONFLICT")
        if outcome == "timeout_after":
            raise AmbiguousERPError("SIMULATED_UNCERTAINTY")
        return "ACCEPTED"

    def lookup(self, event_id: str, payload_hash: str) -> str:
        _event_id(event_id)
        if not self.lookup_available:
            return "UNKNOWN"
        with self.db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            previous = conn.execute("SELECT payload_hash FROM simulated_erp_inbox WHERE event_id=%s",
                                    (event_id,)).fetchone()
        if previous is None:
            return "NOT_FOUND"
        return "ACCEPTED" if previous["payload_hash"] == payload_hash else "CONFLICT"


def _adapter(adapter, db):
    adapter = SimulatedERP(db) if adapter is None else adapter
    if not isinstance(adapter, SimulatedERP):
        raise ValueError("Only the local simulated ERP adapter is implemented.")
    return adapter


def _view(row, action):
    if row is None:
        return {"event_id": None, "state": "IDLE", "action": "IDLE", "adapter": "simulated_erp"}
    return {"event_id": row["id"], "plan_hash": row["plan_hash"], "state": row["state"],
            "attempts": row["attempts"], "last_error": row["last_error"], "action": action,
            "adapter": "simulated_erp", "customer_delivery_established": False}


def _history(conn, previous, row, actor, action):
    conn.execute("""INSERT INTO workflow_outbox_events
        (event_id,actor,action,previous_state,new_state,attempt) VALUES (%s,%s,%s,%s,%s,%s)""",
        (row["id"], actor, action, previous, row["state"], row["attempts"]))
    conn.execute("""INSERT INTO audit_events(actor,event_type,subject_type,subject_id,payload)
        VALUES (%s,'OUTBOX_TRANSITION','outbox',%s,%s)""",
        (actor, row["id"], Jsonb({"action": action, "previous_state": previous,
            "new_state": row["state"], "attempt": row["attempts"],
            "plan_hash": row["plan_hash"], "adapter": "simulated_erp"})))


def _workflow_state(conn, row):
    target = {"DELIVERED": "MONITORING", "FAILED": "ESCALATED",
              "RECONCILE_REQUIRED": "RECONCILE_REQUIRED", "RETRY": "COMMITTED"}.get(row["state"])
    if target:
        # Do not erase an independent escalation/closure on the recovery itself.
        conn.execute("""UPDATE workflow_runs SET state=%s,version=version+1,updated_at=clock_timestamp()
            WHERE plan_hash=%s AND state IN ('COMMITTED','MONITORING','RECONCILE_REQUIRED') AND state<>%s""",
            (target, row["plan_hash"], target))


def _post_commit_issues(conn, plan_hash):
    # Import only at the operation boundary; the workflow writes this outbox in
    # its own transaction and does not need to depend on worker implementation.
    from flexsetu.workflow import post_commit_issues
    return post_commit_issues(conn, plan_hash)


def _transition(conn, row, actor, state, error, action, *, delay_seconds=0):
    previous = row["state"]
    changed = conn.execute("""UPDATE workflow_outbox SET state=%s,last_error=%s,
        claim_token=NULL,lease_until=NULL,updated_at=clock_timestamp(),
        next_attempt_at=clock_timestamp()+%s WHERE id=%s RETURNING *""",
        (state, error, timedelta(seconds=delay_seconds), row["id"])).fetchone()
    _history(conn, previous, changed, actor, action)
    _workflow_state(conn, changed)
    return changed


def dispatch_one(db: Database, token: str, adapter: SimulatedERP | None = None, *,
                 max_attempts: int = 3, lease_seconds: int = 30, backoff_seconds: int = 1) -> dict:
    """Claim at most one command, release locks, send, then record a fenced result.

    Expired in-flight claims become ambiguous, never automatically resent. A late
    worker cannot overwrite a new claim or turn its expired lease into success.
    """
    _bounded(max_attempts, 1, 3)
    _bounded(lease_seconds, 1, 300)
    _bounded(backoff_seconds, 1, 300)
    adapter = _adapter(adapter, db)
    with db.connect() as conn, conn.transaction():
        actor = authenticate(conn, token, {"worker"})["id"]
        row = conn.execute("""SELECT * FROM workflow_outbox
            WHERE (state IN ('PENDING','RETRY') AND next_attempt_at<=clock_timestamp())
               OR (state='SENDING' AND lease_until<=clock_timestamp())
            ORDER BY next_attempt_at,created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
        if row is None:
            return _view(None, "IDLE")
        if row["state"] == "SENDING":
            row = _transition(conn, row, actor, "RECONCILE_REQUIRED", "LEASE_EXPIRED", "CLAIM_EXPIRED")
            return _view(row, "CLAIM_EXPIRED")
        run = conn.execute("SELECT state FROM workflow_runs WHERE plan_hash=%s FOR UPDATE",
                           (row["plan_hash"],)).fetchone()
        if run is None or run["state"] not in {"COMMITTED", "MONITORING"}:
            row = _transition(conn, row, actor, "FAILED", "WORKFLOW_NOT_DISPATCHABLE", "DISPATCH_BLOCKED")
            return _view(row, "DISPATCH_BLOCKED")
        try:
            issues = _post_commit_issues(conn, row["plan_hash"])
        except (ValueError, Conflict, NotFound):
            issues = ("COMMITTED_BASIS_INVALID",)
        if issues:
            conn.execute("""UPDATE workflow_runs SET state='ESCALATED',version=version+1,
                updated_at=clock_timestamp() WHERE plan_hash=%s""", (row["plan_hash"],))
            conn.execute("""INSERT INTO audit_events(actor,event_type,subject_type,subject_id,payload)
                VALUES (%s,'RECOVERY_DISPATCH_BLOCKED','recovery_plan',%s,%s)""",
                (actor, row["plan_hash"], Jsonb({"issues": list(issues), "adapter": "simulated_erp"})))
            row = _transition(conn, row, actor, "FAILED", "POST_COMMIT_INPUT_CHANGED", "DISPATCH_BLOCKED")
            return _view(row, "DISPATCH_BLOCKED")
        if row["attempts"] >= max_attempts:
            row = _transition(conn, row, actor, "FAILED", "ATTEMPTS_EXHAUSTED", "ESCALATED")
            return _view(row, "ESCALATED")
        previous = row["state"]
        claim = token_urlsafe(24)
        row = conn.execute("""UPDATE workflow_outbox SET state='SENDING',attempts=attempts+1,
            claim_token=%s,lease_until=clock_timestamp()+%s,updated_at=clock_timestamp(),last_error=NULL
            WHERE id=%s RETURNING *""", (claim, timedelta(seconds=lease_seconds), row["id"])).fetchone()
        _history(conn, previous, row, actor, "CLAIMED")
    # No database transaction/row lock spans the adapter operation.
    error = None
    try:
        if adapter.send(row["id"], row["payload"]) != "ACCEPTED":
            raise AmbiguousERPError("UNKNOWN_RESPONSE")
        state = "DELIVERED"
    except TransientERPError:
        state = "RETRY" if row["attempts"] < max_attempts else "FAILED"
        error = "TRANSIENT_REJECTION" if state == "RETRY" else "ATTEMPTS_EXHAUSTED"
    except PermanentERPError:
        state, error = "FAILED", "PERMANENT_REJECTION"
    except Exception:
        # Unexpected adapter errors can occur after acceptance. Their text may
        # contain secrets; do not persist it or classify uncertainty as rejection.
        state, error = "RECONCILE_REQUIRED", "AMBIGUOUS_OUTCOME"
    with db.connect() as conn, conn.transaction():
        actor = authenticate(conn, token, {"worker"})["id"]
        current = conn.execute("SELECT * FROM workflow_outbox WHERE id=%s FOR UPDATE", (row["id"],)).fetchone()
        if current["state"] != "SENDING" or current["claim_token"] != claim:
            return _view(current, "STALE_CLAIM")
        now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        if current["lease_until"] <= now:
            state, error = "RECONCILE_REQUIRED", "LEASE_EXPIRED"
        delay = min(300, backoff_seconds * 2 ** (current["attempts"] - 1)) if state == "RETRY" else 0
        changed = _transition(conn, current, actor, state, error, "DISPATCH_RESULT", delay_seconds=delay)
        return _view(changed, "DISPATCH_RESULT")


def reconcile_one(db: Database, token: str, event_id: str, adapter: SimulatedERP | None = None, *,
                  max_attempts: int = 3, lease_seconds: int = 30, backoff_seconds: int = 1) -> dict:
    """Read authoritative simulated remote state before any retry of ambiguity."""
    _event_id(event_id)
    _bounded(max_attempts, 1, 3)
    _bounded(lease_seconds, 1, 300)
    _bounded(backoff_seconds, 1, 300)
    adapter = _adapter(adapter, db)
    with db.connect() as conn, conn.transaction():
        actor = authenticate(conn, token, {"worker"})["id"]
        row = conn.execute("SELECT * FROM workflow_outbox WHERE id=%s FOR UPDATE", (event_id,)).fetchone()
        if row is None:
            raise NotFound("Outbox event not found.")
        if row["state"] == "DELIVERED":
            return _view(row, "ALREADY_ACCEPTED")
        if row["state"] != "RECONCILE_REQUIRED":
            raise Conflict("Only uncertain outbox events may be reconciled.")
        now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        if row["claim_token"] is not None and row["lease_until"] > now:
            raise Conflict("Outbox reconciliation is already in progress.")
        claim = token_urlsafe(24)
        row = conn.execute("""UPDATE workflow_outbox SET claim_token=%s,lease_until=clock_timestamp()+%s,
            updated_at=clock_timestamp() WHERE id=%s RETURNING *""",
            (claim, timedelta(seconds=lease_seconds), event_id)).fetchone()
        _history(conn, row["state"], row, actor, "RECONCILIATION_STARTED")
    try:
        outcome = adapter.lookup(event_id, _payload_hash(row["payload"]))
    except Exception:
        outcome = "UNKNOWN"
    if outcome == "ACCEPTED":
        state, error = "DELIVERED", None
    elif outcome == "NOT_FOUND":
        state = "RETRY" if row["attempts"] < max_attempts else "FAILED"
        error = "PROVEN_NOT_ACCEPTED" if state == "RETRY" else "ATTEMPTS_EXHAUSTED"
    elif outcome == "CONFLICT":
        state, error = "FAILED", "REMOTE_CONTENT_CONFLICT"
    else:
        state, error = "RECONCILE_REQUIRED", "REMOTE_STATE_UNKNOWN"
    with db.connect() as conn, conn.transaction():
        actor = authenticate(conn, token, {"worker"})["id"]
        current = conn.execute("SELECT * FROM workflow_outbox WHERE id=%s FOR UPDATE", (event_id,)).fetchone()
        if current["state"] != "RECONCILE_REQUIRED" or current["claim_token"] != claim:
            return _view(current, "STALE_CLAIM")
        now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        if current["lease_until"] <= now:
            state, error = "RECONCILE_REQUIRED", "LEASE_EXPIRED"
        delay = min(300, backoff_seconds * 2 ** max(0, current["attempts"] - 1)) if state == "RETRY" else 0
        changed = _transition(conn, current, actor, state, error, "RECONCILIATION_RESULT", delay_seconds=delay)
        return _view(changed, "RECONCILIATION_RESULT")
