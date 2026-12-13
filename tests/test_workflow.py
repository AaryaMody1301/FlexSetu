"""Real transactional recovery, stale evidence, replay and competing commits."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import psycopg
from psycopg import sql
import pytest

from flexsetu.authorization import provision_principal, revoke_principal
from flexsetu.consent import prepare_consent, confirm_consent, revoke_consent
from flexsetu.errors import Conflict
from flexsetu.importing import import_dataset
from flexsetu.reservations import reserve_stock
from flexsetu.workflow import (approve_recovery, commit_recovery, inspect_recovery,
                              monitor_recovery, propose_recovery, replan_recovery)

pytestmark = pytest.mark.postgres


@pytest.fixture
def recovery(pg_db, dataset):
    # Shift the historical synthetic fixture into a future test horizon. These
    # imported originals are then immutable throughout all workflow operations.
    now = datetime.now(timezone.utc)
    buckets = (now+timedelta(hours=1), now+timedelta(hours=25))
    for order in dataset["orders"]:
        order["original_due_at"] = buckets[0].isoformat()
    dataset["supply_events"][0]["arrival_at"] = (now+timedelta(hours=24)).isoformat()
    import_dataset(pg_db, dataset)
    tokens = {role: provision_principal(pg_db, role, role) for role in ("planner", "manager", "worker")}
    tokens.update({oid: provision_principal(pg_db, "customer-"+oid, "customer", "CUSTOMER-"+oid)
                   for oid in ("A", "B", "C")})
    request = {"snapshot": {"incident_id": "INC-SHORTAGE-001", "buckets": buckets},
               "hypothetical": {"A": {"minimum": 20}, "B": {"minimum": 10}, "C": {"minimum": 30}}}
    return pg_db, tokens, request


def prepared(recovery):
    db, tokens, request = recovery
    proposal = propose_recovery(db, tokens["planner"], request)
    phash = proposal["plan_hash"]
    consents = {}
    for oid in ("A", "B", "C"):
        challenge = prepare_consent(db, tokens[oid], phash, oid,
                                   datetime.now(timezone.utc)+timedelta(minutes=10))
        consent = confirm_consent(db, tokens[oid], challenge["challenge_id"], challenge["terms_hash"], True)
        consents[oid] = consent["id"]
    approval = approve_recovery(db, tokens["manager"], {
        "plan_hash": phash, "consents": consents, "idempotency_key": "approve-main"})
    return db, tokens, request, proposal, consents, approval


def counts(db):
    tables = ("consents", "order_revisions", "reservations", "reservation_requests",
              "workflow_supply_claims", "workflow_outbox", "audit_events")
    with db.connect() as conn:
        return {t: conn.execute(sql.SQL("SELECT COUNT(*) AS n FROM {}").format(sql.Identifier(t))).fetchone()["n"]
                for t in tables}


def test_customer_evidence_approval_atomic_commit_and_exact_replay(recovery):
    db, tokens, _, proposal, _, approval = prepared(recovery)
    with db.connect() as conn:
        original = conn.execute("SELECT * FROM orders ORDER BY id").fetchall()
    request = {"approval_id": approval["approval_id"], "idempotency_key": "commit-main"}
    result = commit_recovery(db, tokens["manager"], request)
    assert result["committed"] is True and result["erp_accepted"] is False
    assert result["delivered_units"] == 0
    assert result["on_hand_units_held"] == 60 and result["future_units_claimed"] == 40
    before = counts(db)
    assert commit_recovery(db, tokens["manager"], request) == result
    assert counts(db) == before
    with db.connect() as conn:
        assert conn.execute("SELECT * FROM orders ORDER BY id").fetchall() == original
        assert conn.execute("SELECT reserved FROM inventory").fetchone()["reserved"] == 60
        assert conn.execute("SELECT COUNT(*) AS n FROM order_revisions WHERE version=2").fetchone()["n"] == 3
    view = inspect_recovery(db, tokens["manager"], proposal["plan_hash"])
    assert view["run"]["state"] == "COMMITTED"
    assert view["plan"]["authorized_for_execution"] is False
    assert {e["event_type"] for e in view["audit"]} >= {"RECOVERY_PROPOSED", "RECOVERY_APPROVED", "RECOVERY_COMMITTED"}
    with pytest.raises(Conflict):
        commit_recovery(db, tokens["manager"], {**request, "approval_id": "changed"})


def test_hypothetical_and_phase3_evidence_cannot_authorize(recovery):
    db, tokens, request = recovery
    proposal = propose_recovery(db, tokens["planner"], request)
    with pytest.raises(Conflict):
        approve_recovery(db, tokens["manager"], {"plan_hash": proposal["plan_hash"],
            "consents": {"A": "phase3-confirmed"}, "idempotency_key": "no-consent"})
    assert counts(db)["consents"] == 0 and counts(db)["reservations"] == 0
    with pytest.raises(Conflict):
        propose_recovery(db, tokens["A"], request)
    with pytest.raises(Conflict):
        approve_recovery(db, tokens["planner"], {"plan_hash": proposal["plan_hash"],
            "consents": {"A": "none"}, "idempotency_key": "wrong-role"})


@pytest.mark.parametrize("change", ["hold", "cancel", "delay", "revocation", "superseded", "expiry"])
def test_stale_inputs_fail_closed_without_partial_commit(recovery, change):
    db, tokens, _, proposal, consents, approval = prepared(recovery)
    if change == "hold":
        reserve_stock(db, {"idempotency_key": "competing", "items": [{"order_id": "A", "quantity": 1,
            "expected_order_version": 1, "expected_inventory_version": 1}]})
    elif change in {"cancel", "delay"}:
        with db.connect() as conn:
            if change == "cancel":
                conn.execute("UPDATE supply_events SET status='CANCELLED',version=version+1")
            else:
                conn.execute("UPDATE supply_events SET arrival_at=arrival_at+interval '2 days',version=version+1")
    elif change == "revocation":
        revoke_consent(db, tokens["A"], consents["A"])
    elif change == "superseded":
        c = prepare_consent(db, tokens["A"], proposal["plan_hash"], "A",
                            datetime.now(timezone.utc)+timedelta(minutes=9))
        confirm_consent(db, tokens["A"], c["challenge_id"], c["terms_hash"], True)
    else:
        # Expire only the approval through an actual short lifetime and database
        # clock wait; never alter immutable historical records to fake expiry.
        approval = approve_recovery(db, tokens["manager"], {"plan_hash": proposal["plan_hash"],
            "consents": consents, "ttl_seconds": 1, "idempotency_key": "expires"})
        import time
        time.sleep(1.05)
    before = counts(db)
    result = commit_recovery(db, tokens["manager"], {"approval_id": approval["approval_id"], "idempotency_key": "stale"})
    assert result["state"] == "STALE" and result["committed"] is False
    after = counts(db)
    assert {k: v for k,v in before.items() if k!="audit_events"} == {k: v for k,v in after.items() if k!="audit_events"}
    assert after["audit_events"] == before["audit_events"]+1


def test_replan_does_not_reuse_consent_or_approval(recovery):
    db, tokens, _, proposal, _, _ = prepared(recovery)
    with db.connect() as conn:
        conn.execute("UPDATE supply_events SET status='CANCELLED',version=version+1")
    status = monitor_recovery(db, tokens["worker"], proposal["plan_hash"])
    assert status["state"] == "STALE"
    result = replan_recovery(db, tokens["planner"], proposal["plan_hash"])
    assert result["plan_hash"] != proposal["plan_hash"]
    assert result["requires_fresh_consent_and_approval"] is True
    assert result["state"] == "AWAITING_APPROVAL" and sum(result["plan"]["unfulfilled"].values()) == 40
    assert counts(db)["consents"] == 3 and counts(db)["reservations"] == 0


def test_existing_holds_are_preserved_not_subtracted_twice(recovery):
    db, tokens, request = recovery
    reserve_stock(db, {"idempotency_key": "existing", "items": [{"order_id": "A", "quantity": 20,
        "expected_order_version": 1, "expected_inventory_version": 1}]})
    db, tokens, _, _, _, approval = prepared(recovery)
    result = commit_recovery(db, tokens["manager"], {"approval_id": approval["approval_id"], "idempotency_key": "with-hold"})
    assert result["on_hand_units_held"] == 40 and result["future_units_claimed"] == 40
    with db.connect() as conn:
        assert conn.execute("SELECT SUM(quantity) AS n FROM reservations").fetchone()["n"] == 60
        assert conn.execute("SELECT reserved FROM inventory").fetchone()["reserved"] == 60


def test_failure_after_stock_update_rolls_back_revisions_claims_and_outbox(recovery):
    db, tokens, _, _, _, approval = prepared(recovery)
    before = counts(db)
    with db.connect() as conn:
        conn.execute("""CREATE FUNCTION reject_outbox() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'injected failure'; END $$""")
        conn.execute("CREATE TRIGGER reject_outbox BEFORE INSERT ON workflow_outbox FOR EACH ROW EXECUTE FUNCTION reject_outbox()")
    request = {"approval_id": approval["approval_id"], "idempotency_key": "rollback"}
    with pytest.raises(psycopg.Error):
        commit_recovery(db, tokens["manager"], request)
    assert counts(db) == before
    with db.connect() as conn:
        assert conn.execute("SELECT reserved FROM inventory").fetchone()["reserved"] == 0
        conn.execute("DROP TRIGGER reject_outbox ON workflow_outbox")
    assert commit_recovery(db, tokens["manager"], request)["committed"] is True


def test_competing_exact_commit_retries_execute_once(recovery):
    db, tokens, _, _, _, approval = prepared(recovery)
    barrier = Barrier(3)
    def run():
        barrier.wait(timeout=5)
        return commit_recovery(db, tokens["manager"], {"approval_id": approval["approval_id"], "idempotency_key": "concurrent"})
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run) for _ in range(2)]
        barrier.wait(timeout=5)
        results = [f.result(timeout=10) for f in futures]
    assert results[0] == results[1]
    assert counts(db)["workflow_outbox"] == 1 and counts(db)["order_revisions"] == 6


def test_new_key_cannot_reexecute_committed_approval(recovery):
    db, tokens, _, proposal, _, approval = prepared(recovery)
    commit_recovery(db, tokens["manager"], {"approval_id": approval["approval_id"], "idempotency_key": "first"})
    before = counts(db)
    with pytest.raises(Conflict):
        commit_recovery(db, tokens["manager"], {"approval_id": approval["approval_id"], "idempotency_key": "second"})
    assert counts(db) == before
    assert monitor_recovery(db, tokens["worker"], proposal["plan_hash"])["state"] == "COMMITTED"


def test_historical_calculation_cannot_become_executable_recovery(recovery):
    db, tokens, request = recovery
    request["snapshot"]["buckets"] = ["2026-01-01T00:00:00Z"]
    with pytest.raises(Conflict, match="future"):
        propose_recovery(db, tokens["planner"], request)


def test_revoked_approving_manager_invalidates_pending_approval(recovery):
    db, tokens, _, _, _, approval = prepared(recovery)
    another = provision_principal(db, "another-manager", "manager")
    revoke_principal(db, "manager")
    result = commit_recovery(db, another, {"approval_id": approval["approval_id"], "idempotency_key": "revoked-manager"})
    assert result["state"] == "STALE" and counts(db)["reservations"] == 0


@pytest.mark.parametrize("future_only", [False, True])
def test_distinct_recoveries_compete_for_shared_stock_and_future_supply(recovery, future_only):
    from test_postgres import wait_for_blocked_sessions
    db, tokens, request = recovery
    with db.connect() as conn:
        if future_only:
            conn.execute("UPDATE inventory SET on_hand=0,version=version+1")
        for oid in ("A", "B"):
            conn.execute("INSERT INTO incidents(id,kind,detected_at) VALUES (%s,'SHORTAGE',clock_timestamp())", ("incident-"+oid,))
            conn.execute("INSERT INTO incident_orders VALUES (%s,%s)", ("incident-"+oid,oid))
    approvals = []
    for oid in ("A", "B"):
        proposal = propose_recovery(db, tokens["planner"], {"snapshot": {**request["snapshot"], "incident_id": "incident-"+oid}})
        c = prepare_consent(db, tokens[oid], proposal["plan_hash"], oid,
                            datetime.now(timezone.utc)+timedelta(minutes=9))
        evidence = confirm_consent(db, tokens[oid], c["challenge_id"], c["terms_hash"], True)
        approvals.append(approve_recovery(db, tokens["manager"], {"plan_hash": proposal["plan_hash"],
            "consents": {oid: evidence["id"]}, "idempotency_key": "approve-"+oid}))
    barrier = Barrier(3)
    def run(item):
        index, approval = item
        barrier.wait(timeout=5)
        return commit_recovery(db, tokens["manager"], {"approval_id": approval["approval_id"],
            "idempotency_key": "racing-"+str(index)})
    with ThreadPoolExecutor(max_workers=2) as pool:
        with db.connect() as blocker, blocker.transaction():
            blocker.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id FOR UPDATE")
            futures = [pool.submit(run, item) for item in enumerate(approvals)]
            barrier.wait(timeout=5)
            wait_for_blocked_sessions(db, blocker.info.backend_pid, 2)
        results = [f.result(timeout=10) for f in futures]
    assert sorted(r["state"] for r in results) == ["COMMITTED", "STALE"]
    with db.connect() as conn:
        assert conn.execute("SELECT reserved FROM inventory").fetchone()["reserved"] <= (0 if future_only else 60)
        assert conn.execute("SELECT COALESCE(SUM(quantity),0) AS n FROM workflow_supply_claims").fetchone()["n"] <= 40
        assert conn.execute("SELECT COUNT(*) AS n FROM workflow_outbox").fetchone()["n"] == 1


def test_multi_sku_warehouse_commit_preserves_resource_conservation(pg_db, dataset):
    now = datetime.now(timezone.utc)
    buckets = (now+timedelta(hours=1),now+timedelta(hours=25))
    dataset["skus"].append({"id":"SKU-SECOND","name":"Synthetic second SKU"})
    dataset["warehouses"].append({"id":"WH-SECOND","name":"Synthetic second warehouse"})
    dataset["inventory"].append({"sku_id":"SKU-SECOND","warehouse_id":"WH-SECOND","on_hand":15,
                                 "observed_at":now.isoformat()})
    dataset["orders"][2].update(sku_id="SKU-SECOND",warehouse_id="WH-SECOND")
    for order in dataset["orders"]:
        order["original_due_at"] = buckets[0].isoformat()
    dataset["supply_events"][0].update(quantity=10,arrival_at=(now+timedelta(hours=24)).isoformat())
    dataset["supply_events"].append({**dataset["supply_events"][0],"id":"SUPPLY-SECOND",
        "sku_id":"SKU-SECOND","warehouse_id":"WH-SECOND","quantity":15,"source_event_id":"TRUCK-SECOND"})
    # Separate resource incidents; the unscoped snapshot includes both.
    dataset["incidents"][0]["order_ids"] = ["A","B"]
    import_dataset(pg_db,dataset)
    tokens = {role:provision_principal(pg_db,role,role) for role in ("planner","manager","worker")}
    tokens.update({o:provision_principal(pg_db,"customer-"+o,"customer","CUSTOMER-"+o) for o in ("A","B","C")})
    db,tokens,_,proposal,_,approval = prepared((pg_db,tokens,{"snapshot":{"buckets":buckets}}))
    result = commit_recovery(db,tokens["manager"],{"approval_id":approval["approval_id"],"idempotency_key":"multi"})
    assert result["on_hand_units_held"]==75 and result["future_units_claimed"]==25
    with db.connect() as conn:
        assert conn.execute("SELECT SUM(reserved) AS n FROM inventory").fetchone()["n"]==75
        assert conn.execute("SELECT SUM(quantity) AS n FROM reservations").fetchone()["n"]==75
        assert conn.execute("SELECT COUNT(*) AS n FROM order_revisions WHERE version=2").fetchone()["n"]==3


@pytest.mark.parametrize("case", ["approve", "swap", "revoked", "tampered", "unchecked", "role", "missing", "wrong-plan"])
def test_manager_review_handoff(recovery, case):
    from flexsetu.review import export_review, approve_reviewed

    db, tokens, request = recovery
    phash = propose_recovery(db, tokens["planner"], request)["plan_hash"]
    if case == "missing":
        with pytest.raises(Conflict):
            export_review(db, tokens["manager"], phash)
        return
    for oid in ("A", "B", "C"):
        challenge = prepare_consent(db, tokens[oid], phash, oid, datetime.now(timezone.utc)+timedelta(minutes=5))
        consent = confirm_consent(db, tokens[oid], challenge["challenge_id"], challenge["terms_hash"], True)
    before = counts(db)
    if case == "role":
        with pytest.raises(Conflict):
            export_review(db, tokens["planner"], phash)
        return
    file = export_review(db, tokens["manager"], phash)
    assert tokens["manager"] not in str(file) and counts(db) == before
    assert len(file["packet"]["orders"]) == 3
    if case != "unchecked":
        file["reviewed"] = True
    token = tokens["manager"]
    if case == "approve":
        result = approve_reviewed(db, token, file, phash)
        assert result["state"] == "APPROVED" and result["plan_hash"] == phash
        assert approve_reviewed(db, token, file, phash) == result
        assert counts(db)["reservations"] == 0
        return
    if case == "swap":
        token = provision_principal(db, "second", "manager")
    elif case == "revoked":
        revoke_consent(db, tokens["C"], consent["id"])
    elif case == "tampered":
        file["packet"]["orders"][0]["terms"]["deliveries"][0]["quantity"] += 1
    with pytest.raises(Conflict):
        approve_reviewed(db, token, file, "0" * 64 if case == "wrong-plan" else phash)
    assert inspect_recovery(db, tokens["manager"], phash)["run"]["state"] == "AWAITING_APPROVAL"
