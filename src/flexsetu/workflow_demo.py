"""Reproducible synthetic Phase 4 demonstrations in disposable test schemas.

The scripted customer actions exercise the authenticated backend; they are not
evidence of real customer consent or live voice acceptance. No application/public
schema is migrated, seeded or modified by these commands.
"""
from collections import defaultdict
from datetime import timedelta
from importlib.resources import files
import json
import re
from statistics import mean, pstdev
import time
from urllib.parse import urlsplit
from uuid import uuid4

from psycopg import sql

from flexsetu import __version__
from flexsetu.authorization import provision_principal
from flexsetu.consent import confirm_consent, prepare_consent, revoke_consent
from flexsetu.database import Database
from flexsetu.importing import import_dataset
from flexsetu.outbox import SimulatedERP, dispatch_one, reconcile_one
from flexsetu.workflow import approve_recovery, commit_recovery, propose_recovery, replan_recovery

CASES = ("normal", "revoked-before-commit", "cancelled-before-commit", "timeout-after",
         "permanent", "transient", "replan")


def _test_database(database_url: str) -> Database:
    # Validate loopback and URL options before allowing any database operation.
    db = Database(database_url)
    if re.fullmatch(r"[a-z][a-z0-9_]*_test", urlsplit(database_url).path.removeprefix("/")) is None:
        raise ValueError("Workflow demonstrations require a dedicated database ending in _test.")
    return db


def _future_fixture(conn):
    now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    buckets = (now + timedelta(hours=1), now + timedelta(hours=25))
    dataset = json.loads(files("flexsetu").joinpath("fixtures/phase1_shortage_001.json").read_text(encoding="utf-8"))
    dataset["dataset_id"] = "phase4_demo_shortage_001"
    for order in dataset["orders"]:
        order["original_due_at"] = buckets[0].isoformat()
        order["original_terms"]["delivery"] = "All units requested in the first future demonstration bucket"
    for inventory in dataset["inventory"]:
        inventory["observed_at"] = now.isoformat()
    for supply in dataset["supply_events"]:
        supply["arrival_at"] = (now + timedelta(hours=24)).isoformat()
    for incident in dataset["incidents"]:
        incident["detected_at"] = now.isoformat()
    return now, buckets, dataset


def _run_case(db: Database, case: str) -> dict:
    with db.connect() as conn:
        now, buckets, dataset = _future_fixture(conn)
    import_dataset(db, dataset)
    with db.connect() as conn:
        originals = conn.execute("SELECT * FROM orders ORDER BY id").fetchall()
    tokens = {role: provision_principal(db, "demo-" + role, role)
              for role in ("planner", "manager", "worker")}
    tokens.update({oid: provision_principal(db, "demo-customer-" + oid, "customer", "CUSTOMER-" + oid)
                   for oid in ("A", "B", "C")})
    proposal = propose_recovery(db, tokens["planner"], {
        "snapshot": {"incident_id": "INC-SHORTAGE-001", "buckets": buckets},
        "hypothetical": {"A": {"minimum": 20}, "B": {"minimum": 10}, "C": {"minimum": 30}},
    })
    phash = proposal["plan_hash"]
    if phash is None:
        raise RuntimeError("Synthetic demonstration did not produce a validated feasible proposal.")
    plan = proposal["plan"]
    timeline = [{"operation": "propose", "state": proposal["state"]}]
    consents = {}
    # These are declared scripted customer actions, separate from the provider
    # and Phase 3 session-confirmation APIs. Every exact read-back is confirmed.
    for oid in ("A", "B", "C"):
        readback = prepare_consent(db, tokens[oid], phash, oid, now + timedelta(minutes=10))
        accepted = confirm_consent(db, tokens[oid], readback["challenge_id"], readback["terms_hash"], True)
        consents[oid] = accepted["id"]
    approval = approve_recovery(db, tokens["manager"], {
        "plan_hash": phash, "consents": consents, "idempotency_key": "demo-approve", "ttl_seconds": 600,
    })
    timeline.append({"operation": "approve", "state": approval["state"]})
    if case == "revoked-before-commit":
        revoke_consent(db, tokens["A"], consents["A"])
        timeline.append({"operation": "scripted_customer_revocation", "state": "REVOKED"})
    elif case in {"cancelled-before-commit", "replan"}:
        with db.connect() as conn:
            conn.execute("UPDATE supply_events SET status='CANCELLED',version=version+1 WHERE id='SUPPLY-001'")
        timeline.append({"operation": "scripted_supply_cancellation", "state": "CANCELLED"})
    committed = commit_recovery(db, tokens["manager"], {
        "approval_id": approval["approval_id"], "idempotency_key": "demo-commit",
    })
    timeline.append({"operation": "commit", "state": committed["state"]})
    replan = None
    if case == "replan":
        replan = replan_recovery(db, tokens["planner"], phash)
        timeline.append({"operation": "replan_without_consent_reuse", "state": replan["state"]})
    elif committed.get("committed"):
        script = {"timeout-after": ("timeout_after",), "permanent": ("permanent",),
                  "transient": ("transient", "accept")}.get(case, ("accept",))
        adapter = SimulatedERP(db, script)
        dispatched = dispatch_one(db, tokens["worker"], adapter)
        timeline.append({"operation": "simulated_erp_dispatch", "state": dispatched["state"]})
        if case == "timeout-after":
            reconciled = reconcile_one(db, tokens["worker"], committed["outbox_id"], adapter)
            timeline.append({"operation": "authoritative_simulated_lookup", "state": reconciled["state"]})
        elif case == "transient":
            # Exercise the actual one-second retry schedule; no SQL clock edits.
            time.sleep(1.05)
            retried = dispatch_one(db, tokens["worker"], adapter)
            timeline.append({"operation": "bounded_retry_after_real_backoff", "state": retried["state"]})
    with db.connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        final_orders = conn.execute("SELECT * FROM orders ORDER BY id").fetchall()
        inventory = conn.execute("SELECT on_hand,reserved FROM inventory").fetchall()
        future_claims = conn.execute("SELECT coalesce(sum(quantity),0) AS n FROM workflow_supply_claims").fetchone()["n"]
        held = conn.execute("SELECT coalesce(sum(quantity),0) AS n FROM reservations").fetchone()["n"]
        consent_count = conn.execute("SELECT count(*) AS n FROM consents").fetchone()["n"]
        revision_count = conn.execute("SELECT count(*) AS n FROM order_revisions").fetchone()["n"]
        outbox = conn.execute("SELECT state,attempts FROM workflow_outbox WHERE plan_hash=%s", (phash,)).fetchone()
        inbox_count = conn.execute("SELECT count(*) AS n FROM simulated_erp_inbox").fetchone()["n"]
        state = conn.execute("SELECT state FROM workflow_runs WHERE plan_hash=%s", (phash,)).fetchone()["state"]
        event_count = conn.execute("SELECT count(*) AS n FROM audit_events").fetchone()["n"]
        # Reconstruct the exact approval chain independently of the commit response.
        verified = conn.execute("""
            SELECT count(DISTINCT r.order_id) AS n
            FROM order_revisions r
            JOIN consent_metadata m ON m.order_id=r.order_id AND m.plan_hash=%s
                AND m.consent_id=r.terms->>'consent_id'
            JOIN consents c ON c.id=m.consent_id AND c.order_id=r.order_id
                AND c.order_version=r.version-1 AND c.terms=r.terms->'terms'
                AND c.state='CONFIRMED' AND c.revoked_at IS NULL
            JOIN consent_challenges h ON h.id=m.challenge_id AND h.terms=c.terms
                AND h.plan_hash=m.plan_hash AND h.order_id=c.order_id
                AND h.principal_id=m.principal_id AND h.customer_id=c.customer_id
                AND h.base_revision=c.order_version AND h.terms_hash=m.terms_hash
            JOIN workflow_plans p ON p.plan_hash=m.plan_hash
            JOIN workflow_approvals a ON a.plan_hash=p.plan_hash
                AND a.consents->>r.order_id=m.consent_id
            JOIN local_principals u ON u.id=a.manager AND u.role='manager' AND u.active
            JOIN audit_events e ON e.subject_id=p.plan_hash AND e.actor=a.manager
                AND e.event_type='RECOVERY_COMMITTED' AND e.payload->>'approval_id'=a.id
            WHERE r.terms->>'plan_hash'=p.plan_hash AND c.captured_at<=a.created_at
                AND (e.payload->>'authorization_checked_at')::timestamptz >= a.created_at
                AND (e.payload->>'authorization_checked_at')::timestamptz
                    < least(c.expires_at,a.expires_at,p.expires_at)
                AND NOT EXISTS (SELECT FROM consent_revocations WHERE consent_id=c.id)
        """, (phash,)).fetchone()["n"]
    immediate = defaultdict(int)
    for allocation in plan["allocations"]:
        if allocation["arrival_bucket"] == 0:
            immediate[allocation["order_id"]] += allocation["quantity"]
    today = {oid: immediate[oid] for oid in ("A", "B", "C")}
    minima = {"A": 20, "B": 10, "C": 30}
    violations = []
    if not plan["validation"]["valid"]:
        violations.append("PROPOSAL_VALIDATION_FAILED")
    if originals != final_orders:
        violations.append("ORIGINAL_ORDER_MUTATED")
    if any(not 0 <= row["reserved"] <= row["on_hand"] for row in inventory):
        violations.append("INVENTORY_BALANCE_INVALID")
    if sum(row["reserved"] for row in inventory) != held:
        violations.append("HOLD_CONSERVATION_FAILED")
    if not 0 <= future_claims <= 40 or held + future_claims > 100:
        violations.append("SUPPLY_OR_DEMAND_BOUND_EXCEEDED")
    expected_state = {"normal": "MONITORING", "revoked-before-commit": "STALE",
                      "cancelled-before-commit": "STALE", "timeout-after": "MONITORING",
                      "permanent": "ESCALATED", "transient": "MONITORING", "replan": "STALE"}[case]
    expected_committed = case not in {"revoked-before-commit", "cancelled-before-commit", "replan"}
    if verified != (len(originals) if expected_committed else 0) or revision_count != len(originals)+verified:
        violations.append("REVISION_AUTHORIZATION_MISMATCH")
    expected_outbox = "FAILED" if case == "permanent" else "DELIVERED"
    observed = (state == expected_state and committed.get("committed") is expected_committed
                and not violations and originals == final_orders
                and ((outbox is not None and outbox["state"] == expected_outbox) if expected_committed else outbox is None)
                and held == (60 if expected_committed else 0)
                and future_claims == (40 if expected_committed else 0)
                and inbox_count == (1 if expected_committed and case != "permanent" else 0))
    if replan is not None:
        observed = (observed and replan["state"] == "AWAITING_APPROVAL"
                    and replan["requires_fresh_consent_and_approval"]
                    and sum(replan["plan"]["unfulfilled"].values()) == 40)
    return {
        "case": case, "synthetic": True, "version": __version__,
        "plan_hash": phash, "state": state, "commit": committed,
        "modeled_metrics": {"first_bucket_allocations": today,
                            "original_on_time_unit_fill": sum(today.values()) / 100,
                            "customer_minima_satisfied": sum(today[oid] >= minima[oid] for oid in minima),
                            "customer_count": 3, "weighted_unmet_minimum": plan["objectives"]["weighted_minimum_shortfall"],
                            "remaining_unfulfilled_demand": sum(plan["unfulfilled"].values())},
        "planning_buckets": [bucket.isoformat() for bucket in buckets],
        "durable_evidence": {"on_hand_units_held": held, "future_units_claimed": future_claims,
                             "consent_records": consent_count, "revision_records": revision_count,
                             "verified_revisions": verified,
                             "outbox_state": outbox["state"] if outbox else None,
                             "dispatch_attempts": outbox["attempts"] if outbox else 0,
                             "simulated_erp_acceptances": inbox_count, "audit_events": event_count},
        "original_orders_unchanged": originals == final_orders, "actual_delivered_units": 0,
        "authorization_basis": "Separately provisioned scoped local credentials and exact explicit read-back; no voice authority.",
        "customer_actions": "Scripted synthetic customer actions; not real customer consent.",
        "real_customer_consent_established": False, "real_erp_connected": False,
        "timeline": timeline, "constraint_violations": violations,
        "expected_outcome_observed": bool(observed),
        "replan": ({"plan_hash": replan["plan_hash"], "state": replan["state"],
                    "requires_fresh_consent_and_approval": replan["requires_fresh_consent_and_approval"],
                    "remaining_unfulfilled_demand": sum(replan["plan"]["unfulfilled"].values()),
                    "new_consent_records": consent_count - 3} if replan else None),
    }


def run_workflow_demo(database_url: str, case: str = "normal") -> dict:
    if not isinstance(case, str) or case not in CASES:
        raise ValueError("Unsupported bounded workflow demonstration case.")
    admin = _test_database(database_url)
    schema = "fs_demo_" + uuid4().hex
    db = Database(database_url, schema=schema)
    created = False
    started = time.perf_counter()
    try:
        with admin.connect() as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        created = True
        db.migrate()
        result = _run_case(db, case)
    finally:
        if created:
            # Only the randomly generated schema owned by this invocation is
            # removed. An error is surfaced if cleanup cannot be established.
            assert re.fullmatch(r"fs_demo_[0-9a-f]{32}", schema)
            with admin.connect() as conn:
                conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    result["isolated_schema_removed"] = True
    result["elapsed_seconds"] = time.perf_counter() - started
    result["reproducibility"] = "Fixed synthetic quantities and scripted outcomes; timestamps, transaction snapshots, IDs and latency vary."
    return result


def evaluate_workflows(database_url: str) -> dict:
    _test_database(database_url)
    started = time.perf_counter()
    outcomes = []
    for case in CASES:
        try:
            outcomes.append(run_workflow_demo(database_url, case))
        except Exception as exc:
            # Keep diagnostic class, not exception text that might contain SQL
            # or connection credentials. Failed executions never count as pass.
            outcomes.append({"case": case, "expected_outcome_observed": False,
                             "error": "CASE_EXECUTION_FAILED", "error_type": type(exc).__name__})
    latencies = [row["elapsed_seconds"] for row in outcomes if "elapsed_seconds" in row]
    return {"synthetic": True, "version": __version__, "case_count": len(outcomes),
            "passed": sum(row["expected_outcome_observed"] for row in outcomes),
            "failed": sum(not row["expected_outcome_observed"] for row in outcomes),
            "cases": outcomes, "elapsed_seconds": time.perf_counter() - started,
            "case_latency_seconds": {"observed": len(latencies), "mean": mean(latencies) if latencies else None,
                                     "population_stddev": pstdev(latencies) if latencies else None},
            "limitations": ["Seven scripted synthetic cases, not real customer or ERP evidence.",
                            "No external inference or paid services; no actual dispatch or delivery.",
                            "Local commitment and simulated ERP command acceptance are distinct outcomes.",
                            "All work uses disposable schemas in an explicit dedicated test database."]}
