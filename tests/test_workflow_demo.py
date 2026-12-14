"""Exercise packaged demonstrations and prove disposable-schema isolation."""
import pytest

from flexsetu.database import Database
from flexsetu.workflow_demo import run_workflow_demo


def _demo_schemas(db):
    with db.connect() as conn:
        return {row["nspname"] for row in conn.execute(
            "SELECT nspname FROM pg_namespace WHERE nspname ~ '^fs_demo_[0-9a-f]{32}$'"
        ).fetchall()}


@pytest.mark.postgres
def test_normal_packaged_workflow_demo_preserves_other_schemas(postgres_url, seeded_db):
    before_schemas = _demo_schemas(seeded_db)
    with seeded_db.connect() as conn:
        originals = conn.execute("SELECT * FROM orders ORDER BY id").fetchall()
        holds = conn.execute("SELECT * FROM inventory").fetchall()
    result = run_workflow_demo(postgres_url)
    assert result["expected_outcome_observed"] and result["isolated_schema_removed"]
    assert result["modeled_metrics"] == {
        "first_bucket_allocations": {"A": 20, "B": 10, "C": 30},
        "original_on_time_unit_fill": 0.6, "customer_minima_satisfied": 3, "customer_count": 3,
        "weighted_unmet_minimum": 0, "remaining_unfulfilled_demand": 0,
    }
    assert result["durable_evidence"]["on_hand_units_held"] == 60
    assert result["durable_evidence"]["verified_revisions"] == 3
    assert result["durable_evidence"]["future_units_claimed"] == 40
    assert result["durable_evidence"]["outbox_state"] == "DELIVERED"
    assert result["durable_evidence"]["simulated_erp_acceptances"] == 1
    assert result["actual_delivered_units"] == 0 and result["real_customer_consent_established"] is False
    assert result["original_orders_unchanged"] and result["constraint_violations"] == []
    assert "fs4-" not in str(result)
    assert _demo_schemas(seeded_db) == before_schemas
    with seeded_db.connect() as conn:
        assert conn.execute("SELECT * FROM orders ORDER BY id").fetchall() == originals
        assert conn.execute("SELECT * FROM inventory").fetchall() == holds


@pytest.mark.postgres
@pytest.mark.parametrize("case", ["revoked-before-commit", "cancelled-before-commit", "replan"])
def test_packaged_stale_evidence_workflows_never_commit(postgres_url, case):
    result = run_workflow_demo(postgres_url, case)
    assert result["expected_outcome_observed"] and result["state"] == "STALE"
    assert result["commit"]["committed"] is False
    assert result["durable_evidence"]["on_hand_units_held"] == 0
    assert result["durable_evidence"]["future_units_claimed"] == 0
    assert result["durable_evidence"]["outbox_state"] is None
    if case == "replan":
        assert result["replan"]["state"] == "AWAITING_APPROVAL"
        assert result["replan"]["remaining_unfulfilled_demand"] == 40
        assert result["replan"]["new_consent_records"] == 0
        assert result["replan"]["requires_fresh_consent_and_approval"] is True


@pytest.mark.postgres
def test_demo_cleans_own_schema_after_unexpected_failure(postgres_url, monkeypatch):
    db = Database(postgres_url)
    before = _demo_schemas(db)
    def fail(db, case):
        raise RuntimeError("controlled demonstration failure")
    monkeypatch.setattr("flexsetu.workflow_demo._run_case", fail)
    with pytest.raises(RuntimeError, match="controlled"):
        run_workflow_demo(postgres_url)
    assert _demo_schemas(db) == before


@pytest.mark.parametrize("url", [
    "postgresql://flexsetu@127.0.0.1/flexsetu",
    "postgresql://flexsetu@127.0.0.1/postgres",
    "postgresql://flexsetu@example.com/flexsetu_test",
    "postgresql://flexsetu@127.0.0.1/flexsetu_test?options=unsafe",
])
def test_demo_rejects_non_test_or_remote_database_without_connecting(url, monkeypatch):
    def fail_connect(self):
        pytest.fail("Unsafe demonstration configuration reached a database.")
    monkeypatch.setattr(Database, "connect", fail_connect)
    with pytest.raises(ValueError):
        run_workflow_demo(url)


@pytest.mark.postgres
def test_missing_commit_evidence_fails_qualification(postgres_url, monkeypatch):
    from flexsetu import workflow

    audit = workflow._audit

    def omit_check_time(conn, actor, event, subject, payload):
        if event == "RECOVERY_COMMITTED":
            payload = {k: v for k, v in payload.items() if k != "authorization_checked_at"}
        audit(conn, actor, event, subject, payload)

    monkeypatch.setattr(workflow, "_audit", omit_check_time)
    result = run_workflow_demo(postgres_url)
    assert not result["expected_outcome_observed"]
    assert result["durable_evidence"]["verified_revisions"] == 0
    assert result["constraint_violations"] == ["REVISION_AUTHORIZATION_MISMATCH"]
