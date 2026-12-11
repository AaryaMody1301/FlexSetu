"""Independent regressions for review-discovered recovery boundary defects."""
from datetime import datetime, timedelta, timezone
import time

import pytest

from flexsetu.consent import confirm_consent, prepare_consent
import flexsetu.workflow as workflow
from test_workflow import recovery, prepared


pytestmark = pytest.mark.postgres


def test_supply_insert_after_revalidation_cannot_remap_committed_lot(recovery, monkeypatch):
    db, tokens, _, _, _, approval = prepared(recovery)
    original = workflow._commit_rows

    def insert_between_validation_and_write(conn, actor, stored, plan, approved):
        # A separate transaction inserts a lexically earlier source after the
        # original source rows were locked and the basis was checked. PostgreSQL
        # row locks do not prevent this phantom. Its identity must never replace
        # the source identity already accepted by customer and manager.
        with db.connect() as concurrent:
            concurrent.execute("""INSERT INTO supply_events
                (id,sku_id,warehouse_id,quantity,arrival_at,status,source,source_event_id)
                SELECT 'A-NEW',sku_id,warehouse_id,1,arrival_at,'CONFIRMED',
                    'review-source','review-event' FROM supply_events LIMIT 1""")
        return original(conn, actor, stored, plan, approved)

    monkeypatch.setattr(workflow, "_commit_rows", insert_between_validation_and_write)
    result = workflow.commit_recovery(db, tokens["manager"], {
        "approval_id": approval["approval_id"], "idempotency_key": "review-phantom"})
    assert result["committed"] is True
    with db.connect() as conn:
        rows = conn.execute("""SELECT s.id,s.quantity,COALESCE(SUM(c.quantity),0) AS claims
            FROM supply_events s LEFT JOIN workflow_supply_claims c ON c.supply_id=s.id
            GROUP BY s.id,s.quantity ORDER BY s.id""").fetchall()
    assert rows == [{"id": "A-NEW", "quantity": 1, "claims": 0},
                    {"id": "SUPPLY-001", "quantity": 40, "claims": 40}]


@pytest.mark.parametrize("expires", ["approval", "first_customer"])
def test_final_execution_gate_rechecks_all_authorization_expiries(recovery, monkeypatch, expires):
    db, tokens, _, proposal, consents, _ = prepared(recovery)
    if expires == "first_customer":
        readback = prepare_consent(db, tokens["A"], proposal["plan_hash"], "A",
                                   datetime.now(timezone.utc)+timedelta(seconds=2))
        consent = confirm_consent(db, tokens["A"], readback["challenge_id"], readback["terms_hash"], True)
        consents["A"] = consent["id"]
    approval = workflow.approve_recovery(db, tokens["manager"], {
        "plan_hash": proposal["plan_hash"], "consents": consents,
        "ttl_seconds": 1 if expires == "approval" else 600,
        "idempotency_key": "review-short-authorization"})
    original = workflow.valid_consent

    def slow_final_validation(conn, cid, phash, oid, *args, **kwargs):
        record = original(conn, cid, phash, oid, *args, **kwargs)
        if oid == "C":
            # Every individual consent was valid when checked. The earlier
            # customer's consent or the manager approval expires afterwards,
            # before the first business mutation. No historical row is edited.
            time.sleep(2.1 if expires == "first_customer" else 1.1)
        return record

    monkeypatch.setattr(workflow, "valid_consent", slow_final_validation)
    result = workflow.commit_recovery(db, tokens["manager"], {
        "approval_id": approval["approval_id"], "idempotency_key": "review-expiry-gate"})
    assert result["state"] == "STALE" and result["committed"] is False
    with db.connect() as conn:
        assert conn.execute("SELECT reserved FROM inventory").fetchone()["reserved"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM order_revisions WHERE version>1").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM workflow_outbox").fetchone()["n"] == 0
