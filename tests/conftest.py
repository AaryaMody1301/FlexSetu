"""Opt-in real PostgreSQL tests, isolated in disposable test-only schemas."""
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from psycopg import sql

from flexsetu.database import Database


def pytest_addoption(parser):
    parser.addoption("--critical-report", type=Path, help="Require the full safety matrix and save fresh JSON.")
    parser.addoption(
        "--require-postgres", action="store_true", default=False,
        help="Fail instead of skipping when FLEXSETU_TEST_DATABASE_URL is missing.",
    )


def pytest_configure(config):
    if path := config.getoption("--critical-report"):
        if path.exists() or not path.parent.is_dir():
            raise pytest.UsageError("Critical report needs an unused file in an existing directory.")
        config.pluginmanager.register(CriticalReport(path))
    config.addinivalue_line("markers", "postgres: requires a real local PostgreSQL test database")
    if config.getoption("--require-postgres") and not os.getenv("FLEXSETU_TEST_DATABASE_URL"):
        raise pytest.UsageError("--require-postgres requires FLEXSETU_TEST_DATABASE_URL.")


@pytest.fixture(scope="session")
def postgres_url():
    url = os.getenv("FLEXSETU_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Real PostgreSQL not configured; set FLEXSETU_TEST_DATABASE_URL.")
    # Refuse a non-test database before opening a connection or creating anything.
    if not re.fullmatch(r"[a-z][a-z0-9_]*_test", urlsplit(url).path.removeprefix("/")):
        pytest.fail("FLEXSETU_TEST_DATABASE_URL must name a dedicated database ending in _test.")
    Database(url)  # Applies the application's loopback-only connection policy.
    return url


@pytest.fixture
def dataset():
    path = Path(__file__).resolve().parents[1] / "fixtures" / "phase1_shortage_001.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def pg_db(postgres_url):
    admin = Database(postgres_url)
    schema = "fs_test_" + uuid4().hex
    with admin.connect() as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    db = Database(postgres_url, schema=schema)
    try:
        db.migrate()
        yield db
    finally:
        # Drop only the unique schema this fixture created, never the DB/public.
        assert re.fullmatch(r"fs_test_[0-9a-f]{32}", schema)
        with admin.connect() as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture
def seeded_db(pg_db, dataset):
    from flexsetu.importing import import_dataset
    import_dataset(pg_db, dataset)
    return pg_db


# Counts pin the intended parameter coverage too. Never export test arguments,
# input text, exception payloads or credentials from the runner.
CRITICAL = {
    "benchmark::infeasible_plan_is_reported_without_claiming_an_executed_simulation": 1,
    "optimizer::invalid_output_fails_closed_and_supply_is_not_double_counted": 1,
    "negotiation::refusal_blocks_more_contacts_to_same_customer": 1,
    "voice_protocol::unsupported_ordering_negatives_and_digits_require_clarification": 12,
    "voice_protocol::frozen_multilingual_corpus_matches_safe_replay_labels_without_model_claim": 1,
    "voice_provider::request_queue_is_bounded_and_sdk_failures_are_sanitized": 1,
    "voice_security::prompt_injection_has_no_authority": 4,
    "voice_security::disconnect_drops_pending_proposal_and_continuation_is_single_use": 1,
    "voice_security::real_postgres_records_are_unchanged_by_confirmed_voice_session": 1,
    "consent::wrong_customer_or_role_cannot_prepare": 3,
    "consent::concurrent_identical_confirmations_capture_once": 1,
    "enterprise_identity::cannot_expand_an_existing_binding_with_a_new_incident": 1,
    "workflow::revoked_approving_manager_invalidates_pending_approval": 1,
    "workflow::stale_inputs_fail_closed_without_partial_commit": 6,
    "workflow::competing_exact_commit_retries_execute_once": 1,
    "workflow::distinct_recoveries_compete_for_shared_stock_and_future_supply": 2,
    "workflow::failure_after_stock_update_rolls_back_revisions_claims_and_outbox": 1,
    "workflow_demo::packaged_stale_evidence_workflows_never_commit": 3,
    "workflow_demo::missing_commit_evidence_fails_qualification": 1,
    "outbox::TestPostgresOutbox::timeout_after_acceptance_requires_lookup_and_never_resends": 1,
    "outbox::TestPostgresOutbox::permanent_rejection_escalates_without_blind_compensation": 1,
}


class CriticalReport:
    def __init__(self, path):
        self.path = path
        self.results = {name: {} for name in CRITICAL}

    def pytest_runtest_logreport(self, report):
        name = report.nodeid.split("[", 1)[0].removeprefix("tests/test_").replace(".py::", "::")
        name = name.replace("::test_", "::")
        if name in self.results:
            record = self.results[name].setdefault(report.nodeid, [])
            record.append(report.when if report.passed and not hasattr(report, "wasxfail") else "failed")

    def summary(self):
        matrix = {}
        for name, count in CRITICAL.items():
            observed = self.results[name]
            matrix[name] = dict(required=count, observed=len(observed), passed=sum(
                stages == ["setup", "call", "teardown"] for stages in observed.values()))
        return {"passed": all(v["required"] == v["observed"] == v["passed"] for v in matrix.values()),
                "tests": matrix}

    def pytest_sessionfinish(self, session, exitstatus):
        result = self.summary()
        with self.path.open("x", encoding="utf-8") as fp:
            json.dump(result, fp, indent=2, sort_keys=True)
            fp.write("\n")
        if not result["passed"] and exitstatus == 0:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
