"""Manager-only file handoff. No browser connection to the approval transaction."""
import hmac
import json
import secrets

from flexsetu.authorization import authenticate
from flexsetu.consent import valid_consent
from flexsetu.errors import Conflict
from flexsetu.workflow import _fresh, _load_plan, _lock_inputs, approve_recovery


def _seal(token, packet):
    # Domain separate from the bearer hash. Never put the credential in the packet.
    body = json.dumps(packet, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hmac.digest(token.encode(), b"flexsetu-review-v1\x00" + body.encode(), "sha256").hex()


def export_review(db, token, plan_hash):
    """Capture exact approved-for-review terms after checking every consent.

    Parameterized reads and row locks only. No approval or audit is created.
    """
    with db.connect() as conn, conn.transaction():
        manager = authenticate(conn, token, {"manager"})
        stored, plan = _load_plan(conn, plan_hash, lock=True)
        run = conn.execute("SELECT state FROM workflow_runs WHERE plan_hash=%s",
                           (plan_hash,)).fetchone()
        if run["state"] != "AWAITING_APPROVAL" or stored["proposer"] == manager["id"]:
            raise Conflict("Plan is unavailable for independent manager review.")
        _lock_inputs(conn, (o.id for o in plan.scenario.orders))
        _fresh(conn, stored, plan)
        expires = min(stored["expires_at"], plan.scenario.buckets[0])
        orders = []
        for order in sorted(plan.scenario.orders, key=lambda o: o.id):
            row = conn.execute("""SELECT consent_id FROM consent_metadata
                WHERE order_id=%s ORDER BY consent_version DESC LIMIT 1""", (order.id,)).fetchone()
            if row is None:
                raise Conflict("Missing required customer consent.")
            consent = valid_consent(conn, row["consent_id"], plan_hash, order.id)
            expires = min(expires, consent["expires_at"])
            orders.append({"consent_id": row["consent_id"], "terms": consent["terms"]})
        packet = {"format": "flexsetu-review-v1", "plan_hash": plan_hash, "orders": orders,
                  "expires_at": expires.isoformat(), "idempotency_key": "review-" + secrets.token_hex(16)}
        result = {"packet": packet, "seal": _seal(token, packet)}
        if len(json.dumps(result, indent=2).encode()) > 240000:
            raise Conflict("Plan exceeds the bounded review file size.")
        return result


def approve_reviewed(db, token, data, expected_hash):
    """The authenticated CLI invocation is the decision. The browser cannot approve."""
    if (not isinstance(data, dict) or set(data) != {"packet", "seal", "reviewed"}
            or data["reviewed"] is not True or not isinstance(data["packet"], dict)
            or data["packet"].get("plan_hash") != expected_hash
            or not isinstance(data["seal"], str) or not data["seal"].isascii()
            or not hmac.compare_digest(data["seal"], _seal(token, data["packet"]))):
        raise Conflict("Invalid or modified manager review file.")
    packet = data["packet"]
    return approve_recovery(db, token, {
        "plan_hash": packet["plan_hash"], "idempotency_key": packet["idempotency_key"],
        "consents": {item["terms"]["order_id"]: item["consent_id"] for item in packet["orders"]},
    })
