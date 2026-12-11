"""Locally authenticated consent and its append-only PostgreSQL ledger."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from threading import Barrier
import time

from pydantic import ValidationError
import psycopg
from psycopg.types.json import Jsonb
import pytest

from flexsetu.authorization import authenticate, provision_principal, revoke_principal
from flexsetu.consent import (
    confirm_consent, prepare_consent, revoke_consent, terms_for_plan, terms_hash, valid_consent,
)
from flexsetu.errors import Conflict
from flexsetu.optimizer import solve
from flexsetu.snapshot import SnapshotRequest, load_snapshot
from flexsetu.workflow import plan_identity


pytestmark = pytest.mark.postgres


class _Setup(dict):
    def __repr__(self):
        return "<Synthetic consent setup; credentials omitted>"


@pytest.fixture
def consent_setup(seeded_db):
    db = seeded_db
    planner = provision_principal(db, "test-planner", "planner")
    customer = provision_principal(db, "test-customer-a", "customer", "CUSTOMER-A")
    other = provision_principal(db, "test-customer-b", "customer", "CUSTOMER-B")
    manager = provision_principal(db, "test-manager", "manager")
    request = SnapshotRequest(buckets=["2026-12-01T18:00:00Z", "2026-12-02T18:00:00Z"])
    plan = solve(load_snapshot(db, request))
    plan_hash = plan_identity(plan)
    with db.connect() as conn, conn.transaction():
        now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        conn.execute(
            """INSERT INTO workflow_plans
               (plan_hash,payload,basis_hash,snapshot_request,proposer,expires_at)
               VALUES (%s,%s,%s,%s,'test-planner',%s)""",
            (plan_hash, Jsonb(plan.model_dump(mode="json")), "b" * 64,
             Jsonb(request.model_dump(mode="json")), now + timedelta(minutes=10)),
        )
        for order in plan.scenario.orders:
            conn.execute(
                "INSERT INTO workflow_order_bases (plan_hash,order_id,base_revision) VALUES (%s,%s,1)",
                (plan_hash, order.id),
            )
        conn.execute("INSERT INTO workflow_runs(plan_hash,state) VALUES (%s,'AWAITING_APPROVAL')", (plan_hash,))
    return _Setup(db=db, planner=planner, customer=customer, other=other,
                  manager=manager, plan=plan, plan_hash=plan_hash, now=now)


def challenge(setup, **overrides):
    args = {"db": setup["db"], "token": setup["customer"], "plan_hash": setup["plan_hash"],
            "order_id": "A", "expires_at": setup["now"] + timedelta(minutes=5)}
    return prepare_consent(**(args | overrides))


def confirmed(setup):
    c = challenge(setup)
    return confirm_consent(setup["db"], setup["customer"], c["challenge_id"], c["terms_hash"], True)


def effective(setup, consent):
    with setup["db"].connect() as conn, conn.transaction():
        conn.execute("SELECT id FROM orders WHERE id='A' FOR UPDATE")
        return valid_consent(conn, consent["id"], setup["plan_hash"], "A")


@pytest.mark.parametrize("token", [None, 42, "", "fs4-" + "é" * 43, "fs4-" + "a" * 43,
                                      {"id": "test-manager", "role": "manager"}])
def test_unauthenticated_or_forged_actor_rejected(consent_setup, token):
    with consent_setup["db"].connect() as conn, conn.transaction(), pytest.raises(Conflict):
        authenticate(conn, token, {"customer", "manager"})


def test_provisioning_hashes_random_credential_and_scope(consent_setup):
    s = consent_setup
    with s["db"].connect() as conn, conn.transaction():
        raw = conn.execute("SELECT * FROM local_principals WHERE id='test-customer-a'").fetchone()
        assert raw["token_hash"] == sha256(s["customer"].encode()).hexdigest()
        assert s["customer"] not in str(raw)
        actor = authenticate(conn, s["customer"], {"customer"})
        assert actor == {"id": "test-customer-a", "role": "customer", "customer_id": "CUSTOMER-A", "active": True}
        assert "token_hash" not in actor
    with pytest.raises(ValidationError):
        provision_principal(s["db"], "bad", "manager", "CUSTOMER-A")
    with pytest.raises(ValidationError):
        provision_principal(s["db"], "bad", "customer")
    with pytest.raises(Conflict):
        provision_principal(s["db"], "test-customer-a", "customer", "CUSTOMER-A")


def test_readback_exact_scope_and_no_implicit_consent(consent_setup):
    s = consent_setup
    c = challenge(s)
    expected = terms_for_plan(s["plan"], "A", 1)
    assert c["terms"] == expected
    assert c["terms_hash"] == terms_hash(expected)
    assert expected["customer_id"] == "CUSTOMER-A"
    assert "CUSTOMER-B" not in c["readback"]
    assert sum(row["quantity"] for row in expected["deliveries"]) + expected["unfulfilled_quantity"] == 40
    with s["db"].connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM consents").fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"] == 0


@pytest.mark.parametrize("actor", ["other", "planner", "manager"])
def test_wrong_customer_or_role_cannot_prepare(consent_setup, actor):
    with pytest.raises(Conflict):
        challenge(consent_setup, token=consent_setup[actor])


@pytest.mark.parametrize("acceptance", [False, None, 1, "true", "yes"])
def test_ambiguous_or_nonboolean_acceptance_never_captures(consent_setup, acceptance):
    s = consent_setup
    c = challenge(s)
    with pytest.raises(Conflict):
        confirm_consent(s["db"], s["customer"], c["challenge_id"], c["terms_hash"], acceptance)
    with s["db"].connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM consents").fetchone()["n"] == 0


def test_exact_confirmation_is_idempotent_and_preserves_orders(consent_setup):
    s = consent_setup
    c = challenge(s)
    with s["db"].connect() as conn:
        orders = conn.execute("SELECT * FROM orders ORDER BY id").fetchall()
    first = confirm_consent(s["db"], s["customer"], c["challenge_id"], c["terms_hash"], True)
    replay = confirm_consent(s["db"], s["customer"], c["challenge_id"], c["terms_hash"], True)
    assert first["id"] == replay["id"] and not first["replayed"] and replay["replayed"]
    assert first["consent_version"] == 1 and effective(s, first)["id"] == first["id"]
    with s["db"].connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM consents").fetchone()["n"] == 1
        assert conn.execute("SELECT * FROM orders ORDER BY id").fetchall() == orders
        assert conn.execute("SELECT count(*) AS n FROM order_revisions").fetchone()["n"] == 3
        assert conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"] == 0


def test_wrong_hash_or_other_customer_cannot_confirm(consent_setup):
    s = consent_setup
    c = challenge(s)
    with pytest.raises(Conflict):
        confirm_consent(s["db"], s["customer"], c["challenge_id"], "0" * 64, True)
    with pytest.raises(Conflict):
        confirm_consent(s["db"], s["other"], c["challenge_id"], c["terms_hash"], True)


def test_consent_revocation_is_append_only_and_idempotent(consent_setup):
    s = consent_setup
    result = confirmed(s)
    with pytest.raises(Conflict):
        revoke_consent(s["db"], s["other"], result["id"])
    assert not revoke_consent(s["db"], s["customer"], result["id"])["replayed"]
    assert revoke_consent(s["db"], s["customer"], result["id"])["replayed"]
    with pytest.raises(Conflict):
        effective(s, result)
    with s["db"].connect() as conn:
        assert conn.execute("SELECT state,revoked_at FROM consents").fetchone() == {"state": "CONFIRMED", "revoked_at": None}
        assert conn.execute("SELECT count(*) AS n FROM consent_revocations").fetchone()["n"] == 1


def test_new_confirmation_supersedes_old_even_identical_terms(consent_setup):
    s = consent_setup
    old = confirmed(s)
    new = confirmed(s)
    assert new["consent_version"] == old["consent_version"] + 1
    with pytest.raises(Conflict):
        effective(s, old)
    assert effective(s, new)["id"] == new["id"]


def test_revoked_principal_invalidates_grant_and_effective_consent(consent_setup):
    s = consent_setup
    result = confirmed(s)
    assert revoke_principal(s["db"], "test-customer-a") == {"id": "test-customer-a", "active": False}
    assert revoke_principal(s["db"], "test-customer-a")["active"] is False
    with pytest.raises(Conflict):
        challenge(s)
    with pytest.raises(Conflict):
        effective(s, result)


def test_new_order_revision_invalidates_readback_and_consent(consent_setup):
    s = consent_setup
    result = confirmed(s)
    c = challenge(s)
    with s["db"].connect() as conn:
        conn.execute("INSERT INTO order_revisions(order_id,version,terms) VALUES ('A',2,'{}'::jsonb)")
    with pytest.raises(Conflict):
        confirm_consent(s["db"], s["customer"], c["challenge_id"], c["terms_hash"], True)
    with pytest.raises(Conflict):
        effective(s, result)


def test_expiry_boundaries_and_aware_timestamps(consent_setup, monkeypatch):
    s = consent_setup
    with pytest.raises(ValidationError):
        challenge(s, expires_at="2026-12-01T18:00:00")
    for expiry in (s["now"] - timedelta(seconds=1), s["now"] + timedelta(hours=2)):
        with pytest.raises(Conflict):
            challenge(s, expires_at=expiry)
    c = challenge(s)
    # Exact equality with an internal DB-clock sample is expired, not inclusive.
    monkeypatch.setattr("flexsetu.consent._now", lambda conn: c["expires_at"])
    with pytest.raises(Conflict):
        confirm_consent(s["db"], s["customer"], c["challenge_id"], c["terms_hash"], True)


def test_effective_consent_expires_at_exact_boundary(consent_setup):
    s = consent_setup
    result = confirmed(s)
    with s["db"].connect() as conn, conn.transaction():
        conn.execute("SELECT id FROM orders WHERE id='A' FOR UPDATE")
        with pytest.raises(Conflict):
            valid_consent(conn, result["id"], s["plan_hash"], "A", now=result["expires_at"])


@pytest.mark.parametrize("state", ["STALE", "COMMITTED", "RECONCILE_REQUIRED", "ESCALATED"])
def test_closed_or_invalidated_proposal_cannot_collect_new_consent(consent_setup, state):
    s = consent_setup
    c = challenge(s)
    with s["db"].connect() as conn:
        conn.execute("UPDATE workflow_runs SET state=%s WHERE plan_hash=%s", (state, s["plan_hash"]))
    with pytest.raises(Conflict):
        challenge(s)
    with pytest.raises(Conflict):
        confirm_consent(s["db"], s["customer"], c["challenge_id"], c["terms_hash"], True)


def test_audit_failure_rolls_back_confirmation_and_can_retry(consent_setup):
    s = consent_setup
    c = challenge(s)
    with s["db"].connect() as conn:
        conn.execute("""CREATE FUNCTION reject_consent_audit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN IF NEW.event_type='CONSENT_CONFIRMED' THEN RAISE EXCEPTION 'injected'; END IF; RETURN NEW; END $$""")
        conn.execute("""CREATE TRIGGER reject_consent_audit BEFORE INSERT ON audit_events
            FOR EACH ROW EXECUTE FUNCTION reject_consent_audit()""")
    with pytest.raises(psycopg.Error):
        confirm_consent(s["db"], s["customer"], c["challenge_id"], c["terms_hash"], True)
    with s["db"].connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM consents").fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM consent_metadata").fetchone()["n"] == 0
        conn.execute("DROP TRIGGER reject_consent_audit ON audit_events")
    assert confirm_consent(s["db"], s["customer"], c["challenge_id"], c["terms_hash"], True)["consent_version"] == 1


@pytest.mark.parametrize("statement", [
    "UPDATE consents SET terms='{}'::jsonb",
    "DELETE FROM consents",
    "UPDATE consent_metadata SET consent_version=99",
    "UPDATE consent_challenges SET terms='{}'::jsonb",
    "DELETE FROM consent_revocations",
])
def test_ledger_rows_reject_ordinary_mutation(consent_setup, statement):
    s = consent_setup
    result = confirmed(s)
    revoke_consent(s["db"], s["customer"], result["id"])
    with pytest.raises(psycopg.errors.CheckViolation), s["db"].connect() as conn:
        conn.execute(statement)


def test_concurrent_identical_confirmations_capture_once(consent_setup):
    s = consent_setup
    c = challenge(s)
    barrier = Barrier(3)
    def worker():
        barrier.wait(timeout=5)
        return confirm_consent(s["db"], s["customer"], c["challenge_id"], c["terms_hash"], True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        with s["db"].connect() as blocker, blocker.transaction():
            blocker.execute("SELECT id FROM orders WHERE id='A' FOR UPDATE")
            tasks = [pool.submit(worker) for _ in range(2)]
            barrier.wait(timeout=5)
            deadline = time.monotonic() + 3
            with s["db"].connect() as monitor:
                while time.monotonic() < deadline:
                    waiting = monitor.execute("SELECT pid,pg_blocking_pids(pid) AS blockers FROM pg_stat_activity").fetchall()
                    chain = {blocker.info.backend_pid}
                    for _ in range(len(waiting)):
                        chain.update(row["pid"] for row in waiting if set(row["blockers"]) & chain)
                    if len(chain) >= 3:
                        break
                    time.sleep(0.02)
                else:
                    pytest.fail("Concurrent confirmations did not wait on the protected order.")
        results = [task.result(timeout=5) for task in tasks]
    assert results[0]["id"] == results[1]["id"]
    assert sum(not result["replayed"] for result in results) == 1
    with s["db"].connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM consents").fetchone()["n"] == 1
