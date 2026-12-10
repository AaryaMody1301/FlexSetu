"""Real PostgreSQL outbox failures; the remote command is explicitly synthetic."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from threading import Event

import psycopg
from psycopg.types.json import Jsonb
import pytest

from flexsetu.authorization import provision_principal, revoke_principal
from flexsetu.errors import Conflict, NotFound
from flexsetu.outbox import (
    PermanentERPError, SimulatedERP, dispatch_one, reconcile_one,
)


@pytest.fixture
def outbox_db(seeded_db, monkeypatch):
    # These tests isolate real PG worker mechanics for a stipulated healthy
    # committed basis. The workflow integration suite checks real consents and
    # supply drift before allowing actual outbox dispatch.
    monkeypatch.setattr("flexsetu.outbox._post_commit_issues", lambda conn, plan_hash: ())
    planner = provision_principal(seeded_db, "outbox-planner", "planner")
    worker = provision_principal(seeded_db, "outbox-worker", "worker")
    manager = provision_principal(seeded_db, "outbox-manager", "manager")
    _insert_event(seeded_db, "event-1")
    return seeded_db, worker, manager, planner


def _insert_event(db, event_id):
    plan_hash = sha256(event_id.encode()).hexdigest()
    with db.connect() as conn, conn.transaction():
        # Isolate outbox mechanics from optimizer/consent setup. End-to-end
        # approved-plan tests independently exercise the actual creation path.
        conn.execute("""INSERT INTO workflow_plans
            (plan_hash,payload,basis_hash,snapshot_request,proposer,expires_at)
            VALUES (%s,'{}',%s,'{}','outbox-planner',clock_timestamp()+interval '1 hour')""",
            (plan_hash, plan_hash))
        conn.execute("INSERT INTO workflow_runs(plan_hash,state) VALUES (%s,'COMMITTED')", (plan_hash,))
        conn.execute("INSERT INTO workflow_outbox(id,plan_hash,payload) VALUES (%s,%s,%s)",
            (event_id, plan_hash, Jsonb({"synthetic": True, "kind": "RECOVERY_COMMITTED", "plan_hash": plan_hash})))
    return plan_hash


def _row(db, event_id="event-1"):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM workflow_outbox WHERE id=%s", (event_id,)).fetchone()


def _remote_count(db):
    with db.connect() as conn:
        return conn.execute("SELECT count(*) AS n FROM simulated_erp_inbox").fetchone()["n"]


def _run_state(db, event_id="event-1"):
    with db.connect() as conn:
        return conn.execute("""SELECT state FROM workflow_runs WHERE plan_hash=(
            SELECT plan_hash FROM workflow_outbox WHERE id=%s)""", (event_id,)).fetchone()["state"]


def _ready(db, event_id="event-1"):
    with db.connect() as conn:
        conn.execute("UPDATE workflow_outbox SET next_attempt_at=clock_timestamp()-interval '1 second' WHERE id=%s",
                     (event_id,))


class TestPostgresOutbox:
    pytestmark = pytest.mark.postgres

    def test_acceptance_and_repeated_worker_are_idempotent_not_delivery(self, outbox_db):
        db, worker, _, _ = outbox_db
        with db.connect() as conn:
            before = conn.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id").fetchall()
        result = dispatch_one(db, worker)
        assert result["state"] == "DELIVERED" and result["attempts"] == 1
        assert result["adapter"] == "simulated_erp"
        assert result["customer_delivery_established"] is False
        assert _run_state(db) == "MONITORING" and _remote_count(db) == 1
        assert dispatch_one(db, worker)["state"] == "IDLE"
        assert reconcile_one(db, worker, "event-1")["action"] == "ALREADY_ACCEPTED"
        assert _remote_count(db) == 1
        with db.connect() as conn:
            assert conn.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id").fetchall() == before
            assert conn.execute("SELECT count(*) AS n FROM workflow_outbox_events").fetchone()["n"] == 2
            evidence = conn.execute("SELECT payload FROM audit_events WHERE event_type='OUTBOX_TRANSITION'").fetchall()
            assert worker not in json.dumps(evidence)

    def test_known_transient_rejection_uses_backoff_then_same_identity(self, outbox_db):
        db, worker, _, _ = outbox_db
        adapter = SimulatedERP(db, ("transient", "accept"))
        first = dispatch_one(db, worker, adapter)
        assert first["state"] == "RETRY" and first["attempts"] == 1
        assert _remote_count(db) == 0 and dispatch_one(db, worker, adapter)["state"] == "IDLE"
        _ready(db)
        second = dispatch_one(db, worker, adapter)
        assert second["event_id"] == first["event_id"] and second["state"] == "DELIVERED"
        assert second["attempts"] == 2 and _remote_count(db) == 1

    def test_three_attempts_are_a_hard_bound(self, outbox_db):
        db, worker, _, _ = outbox_db
        adapter = SimulatedERP(db, ("transient",) * 3)
        for attempt in range(1, 4):
            _ready(db)
            result = dispatch_one(db, worker, adapter)
            assert result["attempts"] == attempt
            assert result["state"] == ("RETRY" if attempt < 3 else "FAILED")
        assert dispatch_one(db, worker, adapter)["state"] == "IDLE"
        assert _row(db)["last_error"] == "ATTEMPTS_EXHAUSTED"
        assert _run_state(db) == "ESCALATED" and _remote_count(db) == 0

    def test_permanent_rejection_escalates_without_blind_compensation(self, outbox_db):
        db, worker, _, _ = outbox_db
        assert dispatch_one(db, worker, SimulatedERP(db, ("permanent",)))["state"] == "FAILED"
        assert _run_state(db) == "ESCALATED" and _remote_count(db) == 0

    def test_timeout_after_acceptance_requires_lookup_and_never_resends(self, outbox_db):
        db, worker, _, _ = outbox_db
        adapter = SimulatedERP(db, ("timeout_after",))
        assert dispatch_one(db, worker, adapter)["state"] == "RECONCILE_REQUIRED"
        assert _remote_count(db) == 1 and _run_state(db) == "RECONCILE_REQUIRED"
        assert dispatch_one(db, worker, adapter)["state"] == "IDLE"
        result = reconcile_one(db, worker, "event-1", adapter)
        assert result["state"] == "DELIVERED" and result["attempts"] == 1
        assert _remote_count(db) == 1 and _run_state(db) == "MONITORING"

    def test_timeout_before_acceptance_needs_proven_absence_before_retry(self, outbox_db):
        db, worker, _, _ = outbox_db
        adapter = SimulatedERP(db, ("timeout_before", "accept"))
        assert dispatch_one(db, worker, adapter)["state"] == "RECONCILE_REQUIRED"
        assert _remote_count(db) == 0
        assert reconcile_one(db, worker, "event-1", adapter)["state"] == "RETRY"
        assert _row(db)["last_error"] == "PROVEN_NOT_ACCEPTED"
        _ready(db)
        assert dispatch_one(db, worker, adapter)["state"] == "DELIVERED"
        assert _remote_count(db) == 1

    def test_unavailable_lookup_stays_unresolved(self, outbox_db):
        db, worker, _, _ = outbox_db
        adapter = SimulatedERP(db, ("unknown",), lookup_available=False)
        dispatch_one(db, worker, adapter)
        assert reconcile_one(db, worker, "event-1", adapter)["state"] == "RECONCILE_REQUIRED"
        assert dispatch_one(db, worker, adapter)["state"] == "IDLE"
        assert _row(db)["attempts"] == 1 and _row(db)["last_error"] == "REMOTE_STATE_UNKNOWN"

    def test_expired_claim_is_ambiguous_even_when_no_record_was_written(self, outbox_db):
        db, worker, _, _ = outbox_db
        with db.connect() as conn:
            conn.execute("""UPDATE workflow_outbox SET state='SENDING',attempts=1,
                claim_token='crashed',lease_until=clock_timestamp()-interval '1 second' WHERE id='event-1'""")
        result = dispatch_one(db, worker)
        assert result["action"] == "CLAIM_EXPIRED" and result["state"] == "RECONCILE_REQUIRED"
        assert _remote_count(db) == 0
        assert reconcile_one(db, worker, "event-1")["state"] == "RETRY"

    def test_crash_after_external_acceptance_reconciles_without_duplicate(self, outbox_db):
        db, worker, _, _ = outbox_db
        adapter = SimulatedERP(db)
        adapter.send("event-1", _row(db)["payload"])
        with db.connect() as conn:
            conn.execute("""UPDATE workflow_outbox SET state='SENDING',attempts=1,
                claim_token='crashed',lease_until=clock_timestamp()-interval '1 second' WHERE id='event-1'""")
        assert dispatch_one(db, worker)["state"] == "RECONCILE_REQUIRED"
        assert reconcile_one(db, worker, "event-1", adapter)["state"] == "DELIVERED"
        assert _row(db)["attempts"] == 1 and _remote_count(db) == 1

    def test_late_dispatch_cannot_report_success_after_lease_expired(self, outbox_db):
        db, worker, _, _ = outbox_db
        class ExpiringERP(SimulatedERP):
            def send(self, event_id, payload):
                result = super().send(event_id, payload)
                with db.connect() as conn:
                    conn.execute("UPDATE workflow_outbox SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",
                                 (event_id,))
                return result
        assert dispatch_one(db, worker, ExpiringERP(db))["state"] == "RECONCILE_REQUIRED"
        assert _row(db)["last_error"] == "LEASE_EXPIRED"
        assert reconcile_one(db, worker, "event-1")["state"] == "DELIVERED"

    def test_worker_is_fenced_when_a_new_claim_replaces_its_claim(self, outbox_db):
        db, worker, _, _ = outbox_db
        class ReclaimedERP(SimulatedERP):
            def send(self, event_id, payload):
                result = super().send(event_id, payload)
                with db.connect() as conn:
                    conn.execute("""UPDATE workflow_outbox SET state='RECONCILE_REQUIRED',claim_token='replacement',
                        lease_until=clock_timestamp()+interval '1 minute' WHERE id=%s""", (event_id,))
                return result
        result = dispatch_one(db, worker, ReclaimedERP(db))
        assert result["action"] == "STALE_CLAIM" and result["state"] == "RECONCILE_REQUIRED"
        assert _row(db)["claim_token"] == "replacement"

    def test_no_database_row_lock_is_held_during_adapter_send(self, outbox_db):
        db, worker, _, _ = outbox_db
        started, finish = Event(), Event()
        class SlowERP(SimulatedERP):
            def send(self, event_id, payload):
                started.set()
                assert finish.wait(timeout=5)
                return super().send(event_id, payload)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(dispatch_one, db, worker, SlowERP(db))
            try:
                assert started.wait(timeout=5)
                with db.connect() as conn, conn.transaction():
                    assert conn.execute("SELECT id FROM workflow_outbox WHERE id='event-1' FOR UPDATE NOWAIT").fetchone()
                assert dispatch_one(db, worker)["state"] == "IDLE"
            finally:
                finish.set()
            assert future.result(timeout=5)["state"] == "DELIVERED"
        assert _remote_count(db) == 1

    def test_skip_locked_allows_another_event_to_progress(self, outbox_db):
        db, worker, _, _ = outbox_db
        _insert_event(db, "event-2")
        with ThreadPoolExecutor(max_workers=1) as pool:
            with db.connect() as conn, conn.transaction():
                conn.execute("SELECT id FROM workflow_outbox WHERE id='event-1' FOR UPDATE")
                result = pool.submit(dispatch_one, db, worker).result(timeout=5)
                assert result["event_id"] == "event-2" and result["state"] == "DELIVERED"
        assert dispatch_one(db, worker)["event_id"] == "event-1"
        assert _remote_count(db) == 2

    def test_role_and_revocation_block_dispatch_and_reconcile(self, outbox_db):
        db, worker, manager, _ = outbox_db
        for token in (manager, "invalid", "é"):
            with pytest.raises(Conflict):
                dispatch_one(db, token)
            with pytest.raises(Conflict):
                reconcile_one(db, token, "event-1")
        revoke_principal(db, "outbox-worker")
        with pytest.raises(Conflict):
            dispatch_one(db, worker)
        assert _row(db)["state"] == "PENDING" and _remote_count(db) == 0

    def test_status_recording_failure_is_not_reported_as_success(self, outbox_db):
        db, worker, _, _ = outbox_db
        class InjectingERP(SimulatedERP):
            def send(self, event_id, payload):
                result = super().send(event_id, payload)
                with db.connect() as conn:
                    conn.execute("""CREATE FUNCTION fail_outbox_status() RETURNS trigger LANGUAGE plpgsql AS $$
                        BEGIN RAISE EXCEPTION 'injected'; END $$""")
                    conn.execute("""CREATE TRIGGER fail_outbox_status BEFORE UPDATE ON workflow_outbox
                        FOR EACH ROW EXECUTE FUNCTION fail_outbox_status()""")
                return result
        with pytest.raises(psycopg.Error):
            dispatch_one(db, worker, InjectingERP(db))
        assert _row(db)["state"] == "SENDING" and _remote_count(db) == 1
        with db.connect() as conn:
            conn.execute("DROP TRIGGER fail_outbox_status ON workflow_outbox")
            conn.execute("UPDATE workflow_outbox SET lease_until=clock_timestamp()-interval '1 second'")
        dispatch_one(db, worker)
        assert reconcile_one(db, worker, "event-1")["state"] == "DELIVERED"
        assert _remote_count(db) == 1

    def test_unexpected_error_text_is_never_persisted(self, outbox_db):
        db, worker, _, _ = outbox_db
        class UnsafeErrorERP(SimulatedERP):
            def send(self, event_id, payload):
                raise RuntimeError("sensitive-token-should-not-appear")
        result = dispatch_one(db, worker, UnsafeErrorERP(db))
        assert result["state"] == "RECONCILE_REQUIRED" and result["last_error"] == "AMBIGUOUS_OUTCOME"
        with db.connect() as conn:
            rows = conn.execute("SELECT payload FROM audit_events WHERE event_type='OUTBOX_TRANSITION'").fetchall()
        assert "sensitive-token" not in json.dumps(result) + json.dumps(rows)

    def test_identity_history_and_remote_records_are_immutable(self, outbox_db):
        db, worker, _, _ = outbox_db
        dispatch_one(db, worker)
        for statement in ("UPDATE workflow_outbox SET payload='{}'", "DELETE FROM workflow_outbox",
                          "DELETE FROM workflow_outbox_events", "UPDATE simulated_erp_inbox SET payload='{}'"):
            with pytest.raises(psycopg.errors.CheckViolation), db.connect() as conn:
                conn.execute(statement)
        assert _row(db)["state"] == "DELIVERED" and _remote_count(db) == 1

    def test_remote_identity_content_conflict_cannot_overwrite_acceptance(self, outbox_db):
        db, _, _, _ = outbox_db
        adapter = SimulatedERP(db)
        payload = _row(db)["payload"]
        assert adapter.send("event-1", payload) == "ACCEPTED"
        assert adapter.send("event-1", payload) == "ACCEPTED"
        with pytest.raises(PermanentERPError):
            adapter.send("event-1", {"changed": True})
        assert _remote_count(db) == 1
        with db.connect() as conn:
            assert conn.execute("SELECT payload FROM simulated_erp_inbox").fetchone()["payload"] == payload

    def test_reconcile_unknown_event_or_known_state_fails_closed(self, outbox_db):
        db, worker, _, _ = outbox_db
        with pytest.raises(NotFound):
            reconcile_one(db, worker, "missing")
        with pytest.raises(Conflict):
            reconcile_one(db, worker, "event-1")

    def test_independent_escalation_blocks_a_pending_remote_command(self, outbox_db):
        db, worker, _, _ = outbox_db
        with db.connect() as conn:
            conn.execute("UPDATE workflow_runs SET state='ESCALATED'")
        result = dispatch_one(db, worker)
        assert result["state"] == "FAILED" and result["action"] == "DISPATCH_BLOCKED"
        assert result["attempts"] == 0 and _remote_count(db) == 0
        assert _run_state(db) == "ESCALATED"

    def test_escalation_during_inflight_acceptance_preserves_both_facts(self, outbox_db):
        db, worker, _, _ = outbox_db
        class EscalatingERP(SimulatedERP):
            def send(self, event_id, payload):
                result = super().send(event_id, payload)
                with db.connect() as conn:
                    conn.execute("UPDATE workflow_runs SET state='ESCALATED'")
                return result
        assert dispatch_one(db, worker, EscalatingERP(db))["state"] == "DELIVERED"
        assert _remote_count(db) == 1 and _run_state(db) == "ESCALATED"

    def test_changed_post_commit_basis_blocks_dispatch(self, outbox_db, monkeypatch):
        db, worker, _, _ = outbox_db
        monkeypatch.setattr("flexsetu.outbox._post_commit_issues", lambda conn, plan_hash: ("SUPPLY_CHANGED",))
        result = dispatch_one(db, worker)
        assert result["action"] == "DISPATCH_BLOCKED" and result["state"] == "FAILED"
        assert result["attempts"] == 0 and _remote_count(db) == 0
        assert _run_state(db) == "ESCALATED"


@pytest.mark.parametrize("name,value", [("max_attempts", 0), ("max_attempts", 4), ("max_attempts", True),
    ("lease_seconds", 0), ("lease_seconds", 301), ("backoff_seconds", -1), ("backoff_seconds", 1.5)])
def test_outbox_bounds_reject_before_database_access(name, value):
    class NoDatabase:
        def connect(self):
            pytest.fail("Invalid configuration must be rejected before connection")
    with pytest.raises(ValueError):
        dispatch_one(NoDatabase(), "unused", **{name: value})


def test_only_simulated_adapter_is_supported():
    with pytest.raises(ValueError, match="simulated"):
        dispatch_one(None, "unused", object())
