"""Public workflow through real PG and the durable, explicitly simulated ERP.

Unlike isolated worker-mechanics tests, these cases do not replace the actual
post-commit consent/supply validator. Every command has real local credentials,
exact customer confirmation, manager approval and atomic commitment first.
"""
from datetime import datetime, timedelta, timezone
import time

import pytest

from flexsetu.authorization import revoke_principal
from flexsetu.consent import confirm_consent, prepare_consent, revoke_consent
from flexsetu.outbox import SimulatedERP, dispatch_one, reconcile_one
from flexsetu.workflow import (
    approve_recovery, commit_recovery, inspect_recovery, monitor_recovery,
)
from test_workflow import prepared, recovery


pytestmark = pytest.mark.postgres


def _committed(recovery):
    db, tokens, request, proposal, consents, approval = prepared(recovery)
    result = commit_recovery(db, tokens["manager"], {
        "approval_id": approval["approval_id"], "idempotency_key": "outbox-workflow-commit"})
    return db, tokens, request, proposal, consents, approval, result


def _business_facts(db):
    with db.connect() as conn:
        return {
            "orders": conn.execute("SELECT * FROM orders ORDER BY id").fetchall(),
            "inventory": conn.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id").fetchall(),
            "revisions": conn.execute("SELECT * FROM order_revisions ORDER BY order_id,version").fetchall(),
            "holds": conn.execute("SELECT * FROM reservations ORDER BY id").fetchall(),
            "future_claims": conn.execute("SELECT * FROM workflow_supply_claims ORDER BY plan_hash,supply_id,order_id").fetchall(),
        }


def _remote_count(db):
    with db.connect() as conn:
        return conn.execute("SELECT count(*) AS n FROM simulated_erp_inbox").fetchone()["n"]


def test_actual_authorized_commit_dispatches_to_simulated_erp_without_delivery(recovery):
    db, tokens, _, proposal, _, _, committed = _committed(recovery)
    before = _business_facts(db)
    result = dispatch_one(db, tokens["worker"])
    assert result["event_id"] == committed["outbox_id"] and result["state"] == "DELIVERED"
    assert result["customer_delivery_established"] is False
    assert result["adapter"] == "simulated_erp" and _remote_count(db) == 1
    assert inspect_recovery(db, tokens["manager"], proposal["plan_hash"])["run"]["state"] == "MONITORING"
    assert monitor_recovery(db, tokens["worker"], proposal["plan_hash"])["issues"] == []
    assert _business_facts(db) == before
    assert sum(row["quantity"] for row in before["holds"]) == 60
    assert sum(row["quantity"] for row in before["future_claims"]) == 40


def test_actual_postcommit_revocation_blocks_pending_dispatch_preserving_holds(recovery):
    db, tokens, _, proposal, consents, _, _ = _committed(recovery)
    before = _business_facts(db)
    revoke_consent(db, tokens["A"], consents["A"])
    result = dispatch_one(db, tokens["worker"])
    assert result["state"] == "FAILED" and result["action"] == "DISPATCH_BLOCKED"
    assert result["attempts"] == 0 and _remote_count(db) == 0
    status = monitor_recovery(db, tokens["worker"], proposal["plan_hash"])
    assert status["state"] == "ESCALATED" and "CUSTOMER_AUTHORITY_CHANGED_AFTER_COMMIT" in status["issues"]
    assert _business_facts(db) == before


@pytest.mark.parametrize("change", ["cancel", "delay_without_version", "quantity_without_version"])
def test_actual_postcommit_supply_changes_block_pending_dispatch(recovery, change):
    db, tokens, _, proposal, _, _, _ = _committed(recovery)
    before = _business_facts(db)
    with db.connect() as conn:
        if change == "cancel":
            conn.execute("UPDATE supply_events SET status='CANCELLED',version=version+1")
        elif change == "delay_without_version":
            conn.execute("UPDATE supply_events SET arrival_at=arrival_at+interval '2 days'")
        else:
            conn.execute("UPDATE supply_events SET quantity=quantity-1")
    result = dispatch_one(db, tokens["worker"])
    assert result["state"] == "FAILED" and result["action"] == "DISPATCH_BLOCKED"
    assert result["attempts"] == 0 and _remote_count(db) == 0
    status = monitor_recovery(db, tokens["worker"], proposal["plan_hash"])
    assert status["state"] == "ESCALATED" and "CONFIRMED_SUPPLY_CHANGED_AFTER_COMMIT" in status["issues"]
    assert _business_facts(db) == before


def test_actual_postcommit_identity_revocation_blocks_pending_dispatch(recovery):
    db, tokens, _, proposal, _, _, _ = _committed(recovery)
    before = _business_facts(db)
    revoke_principal(db, "customer-A")
    assert dispatch_one(db, tokens["worker"])["action"] == "DISPATCH_BLOCKED"
    assert _remote_count(db) == 0
    assert monitor_recovery(db, tokens["worker"], proposal["plan_hash"])["state"] == "ESCALATED"
    assert _business_facts(db) == before


@pytest.mark.parametrize("change", ["reserved_mismatch", "on_hand_loss"])
def test_actual_postcommit_hold_corruption_requires_reconciliation(recovery, change):
    db, tokens, _, proposal, _, _, _ = _committed(recovery)
    with db.connect() as conn:
        if change == "reserved_mismatch":
            conn.execute("UPDATE inventory SET reserved=reserved-1")
        else:
            conn.execute("UPDATE inventory SET on_hand=on_hand-1,reserved=reserved-1")
    changed_facts = _business_facts(db)
    result = dispatch_one(db, tokens["worker"])
    assert result["state"] == "FAILED" and result["action"] == "DISPATCH_BLOCKED"
    assert result["attempts"] == 0 and _remote_count(db) == 0
    status = monitor_recovery(db, tokens["worker"], proposal["plan_hash"])
    assert status["state"] == "ESCALATED" and "ON_HAND_HOLDS_REQUIRE_RECONCILIATION" in status["issues"]
    # Detection preserves the observed loss and immutable holds for an operator;
    # it cannot silently erase holds or manufacture replacement stock.
    assert _business_facts(db) == changed_facts
    assert sum(row["quantity"] for row in changed_facts["holds"]) == 60


def test_actual_consent_expiry_after_commit_does_not_erase_accepted_decision(recovery):
    db, tokens, _, proposal, consents, _ = prepared(recovery)
    # Create an actual short-lived replacement before commitment. Do not alter
    # immutable evidence, fake an expired row or sleep for a ten-minute fixture.
    challenge = prepare_consent(db, tokens["A"], proposal["plan_hash"], "A",
                                datetime.now(timezone.utc)+timedelta(seconds=3))
    grant = confirm_consent(db, tokens["A"], challenge["challenge_id"], challenge["terms_hash"], True)
    consents["A"] = grant["id"]
    approval = approve_recovery(db, tokens["manager"], {"plan_hash": proposal["plan_hash"],
        "consents": consents, "idempotency_key": "approve-short-consent"})
    commit_recovery(db, tokens["manager"], {"approval_id": approval["approval_id"],
                                          "idempotency_key": "commit-short-consent"})
    before = _business_facts(db)
    with db.connect() as conn:
        seconds = conn.execute("""SELECT EXTRACT(EPOCH FROM expires_at-clock_timestamp()) AS seconds
            FROM consents WHERE id=%s""", (grant["id"],)).fetchone()["seconds"]
    assert seconds < 3
    time.sleep(max(0, float(seconds)) + 0.05)
    with db.connect() as conn:
        assert conn.execute("SELECT expires_at<clock_timestamp() AS expired FROM consents WHERE id=%s",
                            (grant["id"],)).fetchone()["expired"] is True
    assert monitor_recovery(db, tokens["worker"], proposal["plan_hash"])["issues"] == []
    assert dispatch_one(db, tokens["worker"])["state"] == "DELIVERED"
    assert _remote_count(db) == 1 and _business_facts(db) == before


def test_actual_ambiguous_acceptance_reconciles_without_reexecuting_business_changes(recovery):
    db, tokens, _, proposal, _, _, committed = _committed(recovery)
    before = _business_facts(db)
    adapter = SimulatedERP(db, ("timeout_after",))
    assert dispatch_one(db, tokens["worker"], adapter)["state"] == "RECONCILE_REQUIRED"
    assert _remote_count(db) == 1 and _business_facts(db) == before
    assert dispatch_one(db, tokens["worker"], adapter)["state"] == "IDLE"
    result = reconcile_one(db, tokens["worker"], committed["outbox_id"], adapter)
    assert result["state"] == "DELIVERED" and result["attempts"] == 1
    assert _remote_count(db) == 1 and _business_facts(db) == before
    assert inspect_recovery(db, tokens["manager"], proposal["plan_hash"])["run"]["state"] == "MONITORING"


def test_actual_inflight_revocation_retains_remote_acceptance_and_escalates(recovery):
    db, tokens, _, proposal, consents, _, _ = _committed(recovery)
    before = _business_facts(db)
    class RevokingERP(SimulatedERP):
        def send(self, event_id, payload):
            result = super().send(event_id, payload)
            # A separate transaction after the command was accepted demonstrates
            # the distributed gap; it cannot retroactively undo remote effects.
            revoke_consent(db, tokens["A"], consents["A"])
            return result
    assert dispatch_one(db, tokens["worker"], RevokingERP(db))["state"] == "DELIVERED"
    assert _remote_count(db) == 1
    status = monitor_recovery(db, tokens["worker"], proposal["plan_hash"])
    assert status["state"] == "ESCALATED" and "CUSTOMER_AUTHORITY_CHANGED_AFTER_COMMIT" in status["issues"]
    assert _business_facts(db) == before
