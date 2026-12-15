"""Authenticated local recovery operations; no model or public mutation endpoint.

Commitment execution here means atomic revisions, on-hand holds, future-supply
claims and an outbox record. It does not mean dispatch, delivery or ERP success.
"""
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
import json
import secrets
from typing import Annotated, Literal

from pydantic import Field
from psycopg.types.json import Jsonb

from flexsetu.authorization import authenticate
from flexsetu.consent import terms_for_plan, valid_consent
from flexsetu.database import Database
from flexsetu.errors import Conflict, NotFound
from flexsetu.optimizer import solve
from flexsetu.planning import Contract, Preference, RecoveryPlan, Scenario
from flexsetu.schemas import Identifier
from flexsetu.snapshot import SnapshotRequest, project_snapshot
from flexsetu.validation import validate_allocations


class ProposalRequest(Contract):
    snapshot: SnapshotRequest
    hypothetical: dict[Identifier, Preference] = Field(default_factory=dict, max_length=30)
    fairness: Literal["none", "minimax_customer_shortfall"] = "none"
    ttl_seconds: Annotated[int, Field(strict=True, ge=30, le=86400)] = 3600


def digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()


def plan_identity(plan: RecoveryPlan) -> str:
    payload = plan.model_dump(mode="json")
    # Runtime is evidence, not part of proposal identity. All inputs/allocations,
    # solver statuses, objective definitions and shortages remain hash-bound.
    payload["solver"].pop("elapsed_seconds")
    return digest(payload)


def _audit(conn, actor, event, plan_hash, payload):
    conn.execute("""INSERT INTO audit_events(actor,event_type,subject_type,subject_id,payload)
        VALUES (%s,%s,'recovery_plan',%s,%s)""", (actor, event, plan_hash, Jsonb(payload)))


def _now(conn):
    return conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def _heads(conn, order_ids):
    return {row["order_id"]: row["version"] for row in conn.execute(
        "SELECT order_id,MAX(version) AS version FROM order_revisions "
        "WHERE order_id=ANY(%s) GROUP BY order_id", (list(order_ids),)).fetchall()}


def _lock_inputs(conn, order_ids):
    # Same order/inventory lock ordering as Phase 1 reserve_stock. Revoke and
    # consent confirmation also lock the order, so commit cannot race them.
    for oid in sorted(order_ids):
        if conn.execute("SELECT id FROM orders WHERE id=%s FOR UPDATE", (oid,)).fetchone() is None:
            raise NotFound("Recovery refers to an unknown order.")
    inventory = conn.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id LIMIT 81 FOR UPDATE").fetchall()
    supply = conn.execute("SELECT * FROM supply_events ORDER BY id LIMIT 81 FOR UPDATE").fetchall()
    if len(inventory)>80 or len(supply)>80:
        raise Conflict("Recovery input limits exceeded.")


def _available_snapshot(conn, request):
    scenario = project_snapshot(conn, request, include_supply_ids=True)
    claimed = {r["supply_id"]: r["quantity"] for r in conn.execute(
        "SELECT supply_id,SUM(quantity)::bigint AS quantity FROM workflow_supply_claims GROUP BY supply_id"
    ).fetchall()}
    lots = []
    sources = dict(scenario.source_versions)
    for lot in scenario.supply:
        if lot.id.startswith("incoming-"):
            sid = scenario.source_versions["supply_lot:"+lot.id]
            quantity = claimed.get(sid, 0)
            if quantity>lot.quantity:
                raise Conflict("Previously committed supply claims require reconciliation.")
            sources["claimed_supply:"+sid] = quantity
            lot = lot.model_copy(update={"quantity": lot.quantity-quantity})
        lots.append(lot)
    return Scenario.model_validate({**scenario.model_dump(), "supply": tuple(lots), "source_versions": sources})


def _basis(scenario):
    data = scenario.model_dump(mode="json")
    data.pop("snapshot_id")
    data["source_versions"].pop("postgres_snapshot", None)
    data.pop("config")
    return digest(data)


def _load_plan(conn, plan_hash, *, lock=False):
    if not isinstance(plan_hash, str) or len(plan_hash)!=64 or any(c not in "0123456789abcdef" for c in plan_hash):
        raise ValueError("Invalid plan hash.")
    row = conn.execute("SELECT * FROM workflow_plans WHERE plan_hash=%s"+
                       (" FOR UPDATE" if lock else ""), (plan_hash,)).fetchone()
    if row is None:
        raise NotFound("Recovery plan not found.")
    plan = RecoveryPlan.model_validate(row["payload"])
    if (plan_identity(plan)!=plan_hash or plan.input_hash!=plan.scenario.fingerprint
            or plan.solver.status not in {"OPTIMAL", "FEASIBLE"}
            or not validate_allocations(plan.scenario, plan.allocations).valid):
        raise Conflict("Stored recovery proposal failed independent validation.")
    return row, plan


def _fresh(conn, stored, plan):
    heads = _heads(conn, (o.id for o in plan.scenario.orders))
    expected = {r["order_id"]: r["base_revision"] for r in conn.execute(
        "SELECT order_id,base_revision FROM workflow_order_bases WHERE plan_hash=%s",
        (stored["plan_hash"],)).fetchall()}
    if heads!=expected:
        raise Conflict("Order revision changed; fresh consent and approval are required.")
    fresh = _available_snapshot(conn, SnapshotRequest.model_validate(stored["snapshot_request"]))
    if _basis(fresh)!=stored["basis_hash"]:
        raise Conflict("Stock or supply changed; refresh the recovery proposal.")
    if _now(conn)>=stored["expires_at"]:
        raise Conflict("Recovery proposal expired.")
    if plan.scenario.buckets[0] <= _now(conn):
        raise Conflict("Modeled dispatch window elapsed; replan before execution.")


def propose_recovery(db: Database, token: str, request: ProposalRequest | dict) -> dict:
    request = ProposalRequest.model_validate(request.model_dump() if isinstance(request, ProposalRequest) else request)
    # No solver runs while write locks are held. The insertion transaction checks
    # every basis again after acquiring shared-resource locks.
    with db.connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        authenticate(conn, token, {"planner"}, lock=False)
        if request.snapshot.buckets[0] <= _now(conn):
            raise Conflict("Executable recovery buckets must be in the future.")
        snapshot = _available_snapshot(conn, request.snapshot)
        heads = _heads(conn, (o.id for o in snapshot.orders))
        if any(v!=1 for v in heads.values()):
            raise Conflict("Committed orders require reconciliation before another executable recovery.")
    data = snapshot.model_dump()
    data["hypothetical"] = request.hypothetical
    data["config"]["fairness"] = request.fairness
    plan = solve(Scenario.model_validate(data))
    if not plan.validation.valid or plan.solver.status not in {"OPTIMAL", "FEASIBLE"}:
        return {"state": "ESCALATED", "plan_hash": None, "plan": plan.model_dump(mode="json"),
                "reason": "No independently validated feasible proposal exists."}
    phash = plan_identity(plan)
    with db.connect() as conn, conn.transaction():
        actor = authenticate(conn, token, {"planner"})
        _lock_inputs(conn, heads)
        if _heads(conn, heads)!=heads or _basis(_available_snapshot(conn, request.snapshot))!=_basis(snapshot):
            raise Conflict("Planning inputs changed during optimization; retry from a fresh snapshot.")
        now = _now(conn)
        inserted = conn.execute("""INSERT INTO workflow_plans
            (plan_hash,payload,basis_hash,snapshot_request,proposer,created_at,expires_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING plan_hash""",
            (phash, Jsonb(plan.model_dump(mode="json")), _basis(snapshot),
             Jsonb(request.snapshot.model_dump(mode="json")), actor["id"], now,
             now+timedelta(seconds=request.ttl_seconds))).fetchone()
        if inserted:
            for oid, version in sorted(heads.items()):
                conn.execute("INSERT INTO workflow_order_bases VALUES (%s,%s,%s)", (phash, oid, version))
            conn.execute("INSERT INTO workflow_runs(plan_hash,state) VALUES (%s,'AWAITING_APPROVAL')", (phash,))
            _audit(conn, actor["id"], "RECOVERY_PROPOSED", phash, {"basis_hash": _basis(snapshot),
                "hypothetical_is_authorization": False, "unfulfilled": plan.unfulfilled})
        state = conn.execute("SELECT state FROM workflow_runs WHERE plan_hash=%s", (phash,)).fetchone()["state"]
    return {"plan_hash": phash, "state": state, "plan": plan.model_dump(mode="json"),
            "authorized_for_execution": False}


def _replay(conn, actor, key, kind, content):
    # This advisory key serializes before reading the immutable result ledger.
    # hash collisions only serialize unrelated requests; they never equate them.
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("workflow-request:"+key,))
    previous = conn.execute("SELECT * FROM workflow_requests WHERE idempotency_key=%s", (key,)).fetchone()
    fingerprint = digest(content)
    if previous:
        if (previous["principal"], previous["kind"], previous["payload_hash"])!=(actor, kind, fingerprint):
            raise Conflict("Idempotency key already belongs to different workflow content.")
        return previous["result"]
    return None


def _record_request(conn, actor, key, kind, content, result):
    conn.execute("INSERT INTO workflow_requests VALUES (%s,%s,%s,%s,%s)",
                 (key, actor, kind, digest(content), Jsonb(result)))


def _approval_authority(conn, approval):
    principal = conn.execute("SELECT role,active FROM local_principals WHERE id=%s FOR SHARE",
                             (approval["manager"],)).fetchone()
    if principal is None or not principal["active"] or principal["role"]!="manager":
        raise Conflict("Approving manager credential is no longer authorized.")


class ApprovalRequest(Contract):
    plan_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$", strict=True)]
    consents: dict[Identifier, Identifier] = Field(min_length=1, max_length=30)
    idempotency_key: Identifier
    ttl_seconds: Annotated[int, Field(strict=True, ge=1, le=3600)] = 600


def approve_recovery(db, token, request: ApprovalRequest | dict):
    request = ApprovalRequest.model_validate(request.model_dump() if isinstance(request, ApprovalRequest) else request)
    content = request.model_dump(mode="json")
    with db.connect() as conn, conn.transaction():
        actor = authenticate(conn, token, {"manager"})
        replay = _replay(conn, actor["id"], request.idempotency_key, "APPROVE", content)
        if replay is not None:
            return replay
        stored, plan = _load_plan(conn, request.plan_hash, lock=True)
        if stored["proposer"]==actor["id"]:
            raise Conflict("The proposer cannot approve their own recovery proposal.")
        _lock_inputs(conn, (o.id for o in plan.scenario.orders))
        _fresh(conn, stored, plan)
        if set(request.consents)!={o.id for o in plan.scenario.orders}:
            raise Conflict("Exact customer consent is required for every affected order.")
        for oid, cid in sorted(request.consents.items()):
            valid_consent(conn, cid, request.plan_hash, oid)
        run = conn.execute("SELECT state FROM workflow_runs WHERE plan_hash=%s", (request.plan_hash,)).fetchone()
        if run["state"] not in {"AWAITING_APPROVAL", "APPROVED"}:
            raise Conflict("Recovery is not eligible for approval.")
        now = _now(conn)
        aid = "approval-"+secrets.token_hex(16)
        expires = min(stored["expires_at"], now+timedelta(seconds=request.ttl_seconds))
        conn.execute("""INSERT INTO workflow_approvals(id,plan_hash,manager,consents,created_at,expires_at)
            VALUES (%s,%s,%s,%s,%s,%s)""", (aid, request.plan_hash, actor["id"], Jsonb(request.consents), now, expires))
        conn.execute("""UPDATE workflow_runs SET state='APPROVED',approval_id=%s,
            version=version+1,updated_at=clock_timestamp() WHERE plan_hash=%s""", (aid, request.plan_hash))
        result = {"approval_id": aid, "plan_hash": request.plan_hash, "state": "APPROVED"}
        _audit(conn, actor["id"], "RECOVERY_APPROVED", request.plan_hash, result)
        _record_request(conn, actor["id"], request.idempotency_key, "APPROVE", content, result)
        return result


class CommitRequest(Contract):
    approval_id: Identifier
    idempotency_key: Identifier


def commit_recovery(db, token, request: CommitRequest | dict):
    request = CommitRequest.model_validate(request.model_dump() if isinstance(request, CommitRequest) else request)
    content = request.model_dump(mode="json")
    with db.connect() as conn, conn.transaction():
        actor = authenticate(conn, token, {"manager"})
        replay = _replay(conn, actor["id"], request.idempotency_key, "COMMIT", content)
        if replay is not None:
            return replay
        approval = conn.execute("SELECT * FROM workflow_approvals WHERE id=%s", (request.approval_id,)).fetchone()
        if approval is None:
            raise NotFound("Recovery approval not found.")
        stored, plan = _load_plan(conn, approval["plan_hash"], lock=True)
        phash = stored["plan_hash"]
        _lock_inputs(conn, (o.id for o in plan.scenario.orders))
        run = conn.execute("SELECT * FROM workflow_runs WHERE plan_hash=%s", (phash,)).fetchone()
        if run["state"]!="APPROVED" or run["approval_id"]!=request.approval_id:
            raise Conflict("Only the current uncommitted approval can execute.")
        try:
            _fresh(conn, stored, plan)
            _approval_authority(conn, approval)
            if _now(conn)>=approval["expires_at"]:
                raise Conflict("Manager approval expired.")
            evidence = [valid_consent(conn, cid, phash, oid)
                        for oid, cid in sorted(approval["consents"].items())]
            _validate_execution_hold_coverage(plan)
            # One explicit authorization linearization point immediately before
            # mutation. Earlier evidence can expire while later records validate.
            execution_at = _now(conn)
            if execution_at>=min(stored["expires_at"], approval["expires_at"],
                                 plan.scenario.buckets[0], *(c["expires_at"] for c in evidence)):
                raise Conflict("Authorization or dispatch window expired before execution.")
        except Conflict as exc:
            # Record the invalidation without rolling it back with an exception.
            conn.execute("""UPDATE workflow_runs SET state='STALE',approval_id=NULL,
                version=version+1,updated_at=clock_timestamp() WHERE plan_hash=%s""", (phash,))
            result = {"state": "STALE", "plan_hash": phash, "committed": False,
                      "reason": str(exc), "requires_fresh_consent_and_approval": True}
            _audit(conn, actor["id"], "RECOVERY_INVALIDATED", phash, result)
            _record_request(conn, actor["id"], request.idempotency_key, "COMMIT", content, result)
            return result
        result = _commit_rows(conn, actor["id"], stored, plan, approval)
        _audit(conn, actor["id"], "RECOVERY_COMMITTED", phash, {
            **result, "approval_id": approval["id"],
            "authorization_checked_at": execution_at.isoformat(),
        })
        _record_request(conn, actor["id"], request.idempotency_key, "COMMIT", content, result)
        return result


def _validate_execution_hold_coverage(plan):
    for lot in plan.scenario.supply:
        used = sum(a.quantity for a in plan.allocations if a.supply_id==lot.id)
        if lot.reserved_for and used!=lot.quantity:
            raise Conflict("Existing holds must be preserved in the executable proposal.")
    # DB currently has local inventory routes, not a transport/substitution
    # authorization catalogue. Those Phase 2 what-ifs cannot execute here.
    for a in plan.allocations:
        lot = next(l for l in plan.scenario.supply if l.id==a.supply_id)
        order = next(o for o in plan.scenario.orders if o.id==a.order_id)
        route = next(r for r in plan.scenario.routes if r.id==a.route_id)
        if (lot.sku, lot.warehouse)!=(order.sku, order.warehouse) or route.lead_buckets:
            raise Conflict("This local execution adapter supports original SKU and local warehouse only.")


def _commit_rows(conn, actor, stored, plan, approval):
    phash = stored["plan_hash"]
    lots = {s.id: s for s in plan.scenario.supply}
    inventory_add = defaultdict(int)
    order_add = defaultdict(int)
    future = defaultdict(int)
    for a in plan.allocations:
        lot = lots[a.supply_id]
        if lot.status=="ON_HAND" and lot.reserved_for is None:
            inventory_add[lot.sku,lot.warehouse]+=a.quantity
            order_add[a.order_id,lot.sku,lot.warehouse]+=a.quantity
        elif lot.status=="CONFIRMED":
            sid = plan.scenario.source_versions["supply_lot:"+lot.id]
            future[sid,a.order_id]+=a.quantity
    request_key = "wf-"+phash[:48]
    conn.execute("INSERT INTO reservation_requests(idempotency_key,payload_hash,result) VALUES (%s,%s,%s)",
                 (request_key, phash, Jsonb({"workflow_plan": phash})))
    for (sku, warehouse), quantity in sorted(inventory_add.items()):
        row = conn.execute("""UPDATE inventory SET reserved=reserved+%s,version=version+1,observed_at=clock_timestamp()
            WHERE sku_id=%s AND warehouse_id=%s AND available_to_promise>=%s AND version<2147483647
            RETURNING version""", (quantity, sku, warehouse, quantity)).fetchone()
        if row is None:
            raise Conflict("Stock capacity or version limit reached; nothing committed.")
        conn.execute("""INSERT INTO inventory_snapshots(sku_id,warehouse_id,on_hand,reserved,version,observed_at)
            SELECT sku_id,warehouse_id,on_hand,reserved,version,observed_at FROM inventory
            WHERE sku_id=%s AND warehouse_id=%s""", (sku, warehouse))
    for (oid, sku, warehouse), quantity in sorted(order_add.items()):
        conn.execute("INSERT INTO reservations(request_key,order_id,sku_id,warehouse_id,quantity) VALUES (%s,%s,%s,%s,%s)",
                     (request_key, oid, sku, warehouse, quantity))
    for (sid, oid), quantity in sorted(future.items()):
        conn.execute("INSERT INTO workflow_supply_claims VALUES (%s,%s,%s,%s)", (phash, sid, oid, quantity))
    for row in conn.execute("SELECT order_id,base_revision FROM workflow_order_bases WHERE plan_hash=%s ORDER BY order_id",
                            (phash,)).fetchall():
        terms = terms_for_plan(plan, row["order_id"], row["base_revision"])
        conn.execute("INSERT INTO order_revisions(order_id,version,terms) VALUES (%s,%s,%s)",
                     (row["order_id"], row["base_revision"]+1,
                      Jsonb({"plan_hash": phash, "consent_id": approval["consents"][row["order_id"]], "terms": terms})))
    event_id = "out-"+phash[:48]
    payload = {"synthetic": True, "plan_hash": phash, "approval_id": approval["id"],
               "allocations": [a.model_dump(mode="json") for a in plan.allocations],
               "unfulfilled": plan.unfulfilled, "operation": "recovery_commit",
               "delivery_completed": False}
    conn.execute("INSERT INTO workflow_outbox(id,plan_hash,payload) VALUES (%s,%s,%s)", (event_id, phash, Jsonb(payload)))
    conn.execute("UPDATE workflow_runs SET state='COMMITTED',version=version+1,updated_at=clock_timestamp() WHERE plan_hash=%s", (phash,))
    result = {"plan_hash": phash, "state": "COMMITTED", "committed": True, "outbox_id": event_id,
              "local_commit_only": True, "erp_accepted": False, "delivered_units": 0,
              "on_hand_units_held": sum(inventory_add.values()), "future_units_claimed": sum(future.values()),
              "unfulfilled": plan.unfulfilled}
    return result


def inspect_recovery(db, token, plan_hash):
    with db.connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        authenticate(conn, token, {"planner", "manager", "worker"}, lock=False)
        stored, plan = _load_plan(conn, plan_hash)
        run = conn.execute("SELECT * FROM workflow_runs WHERE plan_hash=%s", (plan_hash,)).fetchone()
        events = conn.execute("""SELECT id,occurred_at,actor,event_type,payload FROM audit_events
            WHERE (subject_type='recovery_plan' AND subject_id=%s) OR payload->>'plan_hash'=%s
            ORDER BY id LIMIT 201""", (plan_hash,plan_hash)).fetchall()
        return {"plan_hash": plan_hash, "run": run, "plan": plan.model_dump(mode="json"),
                "expires_at": stored["expires_at"], "audit": events[:200], "audit_truncated": len(events)>200}


def post_commit_issues(conn, plan_hash):
    """Detect new risk without treating historical consent expiry as revocation.

    This read is a bounded local observation, not a distributed transaction with
    ERP. A risk discovered after an external send still requires reconciliation.
    """
    _, plan = _load_plan(conn, plan_hash)
    issues = []
    approval = conn.execute("""SELECT a.consents,p.active,p.role FROM workflow_approvals a JOIN workflow_runs r
        ON r.approval_id=a.id JOIN local_principals p ON p.id=a.manager
        WHERE r.plan_hash=%s""", (plan_hash,)).fetchone()
    if approval is None:
        return ["APPROVAL_HISTORY_MISSING"]
    if not approval["active"] or approval["role"]!="manager":
        issues.append("MANAGER_AUTHORITY_CHANGED_AFTER_COMMIT")
    for cid in approval["consents"].values():
        row = conn.execute("""SELECT c.state,c.revoked_at,p.active,
            EXISTS(SELECT 1 FROM consent_revocations r WHERE r.consent_id=c.id) AS revoked
            FROM consents c JOIN consent_metadata m ON m.consent_id=c.id
            JOIN local_principals p ON p.id=m.principal_id WHERE c.id=%s""", (cid,)).fetchone()
        if row is None or row["revoked"] or row["revoked_at"] or not row["active"] or row["state"]!="CONFIRMED":
            issues.append("CUSTOMER_AUTHORITY_CHANGED_AFTER_COMMIT")
    resources = {(lot.sku,lot.warehouse) for lot in plan.scenario.supply
                 if lot.status=="ON_HAND" and any(a.supply_id==lot.id for a in plan.allocations)}
    for sku,warehouse in sorted(resources):
        inventory = conn.execute("SELECT reserved,on_hand FROM inventory WHERE sku_id=%s AND warehouse_id=%s",
                                 (sku,warehouse)).fetchone()
        held = conn.execute("SELECT COALESCE(SUM(quantity),0) AS total FROM reservations WHERE sku_id=%s AND warehouse_id=%s",
                            (sku,warehouse)).fetchone()["total"]
        if inventory is None or inventory["reserved"]!=held or inventory["on_hand"]<held:
            issues.append("ON_HAND_HOLDS_REQUIRE_RECONCILIATION")
    rows = conn.execute("""SELECT DISTINCT s.* FROM supply_events s JOIN workflow_supply_claims c
        ON c.supply_id=s.id WHERE c.plan_hash=%s ORDER BY s.id""", (plan_hash,)).fetchall()
    for row in rows:
        lot_ids = {lot.id for lot in plan.scenario.supply
                   if plan.scenario.source_versions.get("supply_lot:"+lot.id)==row["id"]}
        allocations = [a for a in plan.allocations if a.supply_id in lot_ids]
        lots = [lot for lot in plan.scenario.supply if lot.id in lot_ids]
        claimed = conn.execute("SELECT SUM(quantity) AS total FROM workflow_supply_claims WHERE supply_id=%s",
                               (row["id"],)).fetchone()["total"]
        invalid = (not allocations or any((lot.sku,lot.warehouse)!=(row["sku_id"],row["warehouse_id"]) for lot in lots)
                   or claimed>row["quantity"] or any(row["arrival_at"]>plan.scenario.buckets[a.dispatch_bucket] for a in allocations))
        if invalid or row["status"]!="CONFIRMED" or row["version"]!=plan.scenario.source_versions.get("supply:"+row["id"]):
            issues.append("CONFIRMED_SUPPLY_CHANGED_AFTER_COMMIT")
    return sorted(set(issues))


def monitor_recovery(db, token, plan_hash):
    """Bounded self-healing before commit; after commit preserve facts/escalate.

    Detection invalidates approval. Replanning creates a proposal only and never
    replays an old customer's consent or manager's approval.
    """
    with db.connect() as conn, conn.transaction():
        actor = authenticate(conn, token, {"planner", "worker"})
        stored, plan = _load_plan(conn, plan_hash, lock=True)
        _lock_inputs(conn, (o.id for o in plan.scenario.orders))
        run = conn.execute("SELECT * FROM workflow_runs WHERE plan_hash=%s", (plan_hash,)).fetchone()
        if run["state"] in {"COMMITTED", "MONITORING", "RECONCILE_REQUIRED", "CLOSED", "ESCALATED"}:
            issues = post_commit_issues(conn, plan_hash)
            state = run["state"]
            if issues and state not in {"CLOSED", "ESCALATED"}:
                state = "ESCALATED"
                conn.execute("""UPDATE workflow_runs SET state='ESCALATED',version=version+1,
                    updated_at=clock_timestamp() WHERE plan_hash=%s""", (plan_hash,))
                _audit(conn, actor["id"], "COMMITTED_RECOVERY_AT_RISK", plan_hash, {"issues": issues})
            return {"state": state, "plan_hash": plan_hash, "issues": issues,
                    "action": "Reconcile external status; no automatic compensation or re-execution."}
        try:
            _fresh(conn, stored, plan)
            if run["approval_id"]:
                approval = conn.execute("SELECT * FROM workflow_approvals WHERE id=%s", (run["approval_id"],)).fetchone()
                _approval_authority(conn, approval)
                if _now(conn)>=approval["expires_at"]:
                    raise Conflict("Approval expired.")
                for oid,cid in sorted(approval["consents"].items()):
                    valid_consent(conn,cid,plan_hash,oid)
            return {"state": run["state"], "plan_hash": plan_hash, "action": "No stale inputs detected."}
        except Conflict as exc:
            if run["state"]!="STALE":
                conn.execute("""UPDATE workflow_runs SET state='STALE',approval_id=NULL,
                    version=version+1,updated_at=clock_timestamp() WHERE plan_hash=%s""", (plan_hash,))
                _audit(conn, actor["id"], "RECOVERY_INVALIDATED", plan_hash, {"reason": str(exc)})
            return {"state": "STALE", "plan_hash": plan_hash,
                    "action": "Generate a fresh proposal and obtain fresh exact consent and approval.",
                    "replan_request": {"snapshot": stored["snapshot_request"],
                                       "hypothetical": {}, "fairness": plan.scenario.config.fairness}}


def replan_recovery(db, token, plan_hash):
    """One explicit recovery attempt, never an automatic consent/approval replay."""
    status = monitor_recovery(db, token, plan_hash)
    if status["state"]!="STALE":
        return status
    return {"previous_plan_hash": plan_hash, "requires_fresh_consent_and_approval": True,
            **propose_recovery(db, token, status["replan_request"])}
