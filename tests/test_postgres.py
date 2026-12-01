"""Database invariants exercised against PostgreSQL, including competing sessions."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
import time

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql
from pydantic import ValidationError
import pytest

from flexsetu.errors import Conflict, InvalidReservation, MigrationError, NotFound
from flexsetu.importing import import_dataset
from flexsetu.main import create_app
from flexsetu.reservations import ReservationItem, ReservationRequest, reserve_stock

pytestmark = pytest.mark.postgres

TABLES = (
    "warehouses", "skus", "customers", "orders", "order_revisions", "inventory",
    "inventory_snapshots", "supply_events", "incidents", "incident_orders",
    "consents", "audit_events", "import_batches", "reservation_requests", "reservations",
)


def request(key="hold-001", order="A", quantity=20, inventory_version=1, order_version=1):
    return ReservationRequest(idempotency_key=key, items=[ReservationItem(
        order_id=order, quantity=quantity, expected_order_version=order_version,
        expected_inventory_version=inventory_version,
    )])


def row(db):
    with db.connect() as conn:
        return conn.execute(
            "SELECT on_hand,reserved,available_to_promise,version FROM inventory"
        ).fetchone()


def counts(db):
    with db.connect() as conn:
        return {name: conn.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(
            sql.Identifier(name))).fetchone()["n"] for name in TABLES}


def state(db):
    return {"counts": counts(db), "inventory": row(db)}


def test_migration_replay_preserves_seeded_records(seeded_db):
    before = state(seeded_db)
    assert seeded_db.migrate() == []
    assert seeded_db.migrate() == []
    assert state(seeded_db) == before


def test_migration_checksum_mismatch_fails_closed(pg_db):
    with pg_db.connect() as conn:
        conn.execute("UPDATE schema_migrations SET checksum=%s", ("0" * 64,))
    with pytest.raises(MigrationError):
        pg_db.migrate()


def test_seed_separates_future_supply_and_hypothetical_consent(seeded_db):
    assert row(seeded_db) == {"on_hand": 60, "reserved": 0, "available_to_promise": 60, "version": 1}
    with seeded_db.connect() as conn:
        assert conn.execute("SELECT sum(quantity) AS n FROM orders").fetchone()["n"] == 100
        assert conn.execute("SELECT sum(quantity) AS n FROM supply_events").fetchone()["n"] == 40
        assert conn.execute("SELECT count(*) AS n FROM consents").fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM order_revisions").fetchone()["n"] == 3


def test_import_replay_cannot_reset_reserved_stock(seeded_db, dataset):
    reserve_stock(seeded_db, request())
    before = state(seeded_db)
    result = import_dataset(seeded_db, dataset)
    assert result["replayed"] is True
    assert state(seeded_db) == before
    changed = deepcopy(dataset)
    changed["warehouses"][0]["name"] += " changed"
    with pytest.raises(Conflict):
        import_dataset(seeded_db, changed)
    assert state(seeded_db) == before


def test_invalid_final_import_record_leaves_database_empty(pg_db, dataset):
    bad = deepcopy(dataset)
    bad["orders"][-1]["quantity"] = -1
    with pytest.raises(ValidationError):
        import_dataset(pg_db, bad)
    assert all(value == 0 for value in counts(pg_db).values())


def test_database_conflict_late_in_import_rolls_back_every_record(seeded_db, dataset):
    # All internal keys are new, but an upstream supply identity is replayed.
    other = deepcopy(dataset)
    replacements = {
        dataset["dataset_id"]: "different-batch",
        "WH-DEMO": "WH-SECOND", "DEMO-BEARING-001": "SKU-SECOND",
        "CUSTOMER-A": "CUSTOMER-D", "CUSTOMER-B": "CUSTOMER-E", "CUSTOMER-C": "CUSTOMER-F",
        "A": "D", "B": "E", "C": "F", "SUPPLY-001": "SUPPLY-002",
        "INC-SHORTAGE-001": "INC-SHORTAGE-002",
    }
    def replace(value):
        if isinstance(value, dict):
            return {key: replace(item) for key, item in value.items()}
        if isinstance(value, list):
            return [replace(item) for item in value]
        return replacements.get(value, value) if isinstance(value, str) else value
    other = replace(other)
    before = state(seeded_db)
    with pytest.raises(Conflict):
        import_dataset(seeded_db, other)
    assert state(seeded_db) == before


@pytest.mark.parametrize("statement", [
    "UPDATE orders SET quantity=quantity+1 WHERE id='A'",
    "UPDATE orders SET original_due_at=original_due_at+interval '1 day' WHERE id='A'",
    "DELETE FROM orders WHERE id='A'",
    "UPDATE order_revisions SET terms='{}'::jsonb WHERE order_id='A'",
    "DELETE FROM order_revisions WHERE order_id='A'",
    "UPDATE inventory_snapshots SET reserved=1",
    "DELETE FROM audit_events",
])
def test_original_and_historical_records_are_immutable(seeded_db, statement):
    before = state(seeded_db)
    with pytest.raises(psycopg.Error), seeded_db.connect() as conn:
        conn.execute(statement)
    assert state(seeded_db) == before


@pytest.mark.parametrize("statement", [
    "UPDATE inventory SET reserved=on_hand+1",
    "UPDATE inventory SET on_hand=-1",
    "UPDATE inventory SET reserved=-1",
    "UPDATE inventory SET version=0",
])
def test_inventory_constraints_reject_direct_invalid_sql(seeded_db, statement):
    with pytest.raises(psycopg.errors.CheckViolation), seeded_db.connect() as conn:
        conn.execute(statement)
    assert row(seeded_db)["reserved"] == 0


def test_reservation_commits_balance_snapshot_and_audit_once(seeded_db):
    before = counts(seeded_db)
    result = reserve_stock(seeded_db, request())
    assert result["idempotency_key"] == "hold-001"
    assert result["allocations"][0]["quantity"] == 20
    assert result["allocations"][0]["inventory_version"] == 2
    assert row(seeded_db) == {"on_hand": 60, "reserved": 20, "available_to_promise": 40, "version": 2}
    after = counts(seeded_db)
    for table in ("reservations", "reservation_requests", "inventory_snapshots", "audit_events"):
        assert after[table] == before[table] + 1
    with seeded_db.connect() as conn:
        assert conn.execute("SELECT quantity,version FROM orders WHERE id='A'").fetchone() == {"quantity": 40, "version": 1}
        assert conn.execute("SELECT result FROM reservation_requests").fetchone()["result"] == result


def test_same_key_replay_is_exact_and_changed_payload_conflicts(seeded_db):
    original = reserve_stock(seeded_db, request())
    before = state(seeded_db)
    assert reserve_stock(seeded_db, request()) == original  # Old expected version is valid for a retry.
    with pytest.raises(Conflict):
        reserve_stock(seeded_db, request(quantity=21))
    changed_actor = request().model_copy(update={"actor": "another-operator"})
    with pytest.raises(Conflict):
        reserve_stock(seeded_db, changed_actor)
    assert state(seeded_db) == before


def test_batch_reordering_is_the_same_idempotent_request(seeded_db):
    items = [request(order="A", quantity=20).items[0], request(order="B", quantity=10).items[0]]
    batch = ReservationRequest(idempotency_key="batch-001", items=items)
    result = reserve_stock(seeded_db, batch)
    before = state(seeded_db)
    reverse = ReservationRequest(idempotency_key="batch-001", items=list(reversed(items)))
    assert reserve_stock(seeded_db, reverse) == result
    assert state(seeded_db) == before
    assert row(seeded_db)["version"] == 2  # Once per inventory resource, not per order.


def test_cannot_overreserve_one_order_when_stock_remains(seeded_db):
    reserve_stock(seeded_db, request(quantity=30))
    before = state(seeded_db)
    with pytest.raises(InvalidReservation):
        reserve_stock(seeded_db, request(key="hold-002", quantity=11, inventory_version=2))
    assert state(seeded_db) == before


def test_future_supply_does_not_allow_an_oversell(seeded_db):
    reserve_stock(seeded_db, request(quantity=40))
    before = state(seeded_db)
    with pytest.raises(InvalidReservation):
        reserve_stock(seeded_db, request(key="hold-002", order="B", quantity=30, inventory_version=2))
    assert state(seeded_db) == before


@pytest.mark.parametrize("inventory_version,order_version", [(2, 1), (1, 2)])
def test_stale_versions_leave_no_request_or_inventory_residue(seeded_db, inventory_version, order_version):
    before = state(seeded_db)
    with pytest.raises(Conflict):
        reserve_stock(seeded_db, request(inventory_version=inventory_version, order_version=order_version))
    assert state(seeded_db) == before


def test_missing_order_in_a_batch_rolls_back_request(seeded_db):
    before = state(seeded_db)
    batch = ReservationRequest(idempotency_key="batch-001", items=[
        request().items[0], request(order="DOES-NOT-EXIST").items[0],
    ])
    with pytest.raises(NotFound):
        reserve_stock(seeded_db, batch)
    assert state(seeded_db) == before


def test_failure_after_balance_update_rolls_back_and_allows_retry(seeded_db):
    before = state(seeded_db)
    with seeded_db.connect() as conn:
        conn.execute("""CREATE FUNCTION reject_test_audit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'injected test audit failure'; END $$""")
        conn.execute("""CREATE TRIGGER reject_test_audit BEFORE INSERT ON audit_events
            FOR EACH ROW EXECUTE FUNCTION reject_test_audit()""")
    with pytest.raises(psycopg.Error):
        reserve_stock(seeded_db, request())
    assert state(seeded_db) == before
    with seeded_db.connect() as conn:
        conn.execute("DROP TRIGGER reject_test_audit ON audit_events")
    reserve_stock(seeded_db, request())
    assert row(seeded_db)["reserved"] == 20


def wait_for_blocked_sessions(db, blocker_pid, minimum=2):
    """Observe real server lock waits, not just thread start times."""
    deadline = time.monotonic() + 3
    with db.connect() as monitor:
        while time.monotonic() < deadline:
            rows = monitor.execute("""SELECT pid,pg_blocking_pids(pid) AS blockers
                FROM pg_stat_activity WHERE datname=current_database()""").fetchall()
            chain = {blocker_pid}
            for _ in range(len(rows)):
                chain.update(item["pid"] for item in rows if set(item["blockers"]) & chain)
            if len(chain) - 1 >= minimum:
                return
            time.sleep(0.02)
    pytest.fail("Competing PostgreSQL sessions did not enter the expected lock wait.")


def compete(db, requests):
    barrier = Barrier(len(requests) + 1)
    def worker(item):
        barrier.wait(timeout=5)
        try:
            return reserve_stock(db, item)
        except (Conflict, InvalidReservation) as error:
            return error
    with ThreadPoolExecutor(max_workers=len(requests)) as pool:
        with db.connect() as blocker, blocker.transaction():
            blocker.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id FOR UPDATE")
            futures = [pool.submit(worker, item) for item in requests]
            barrier.wait(timeout=5)
            wait_for_blocked_sessions(db, blocker.info.backend_pid, len(requests))
        return [future.result(timeout=10) for future in futures]


def test_concurrent_identical_retries_commit_only_once(seeded_db):
    before = counts(seeded_db)
    outcomes = compete(seeded_db, [request(), request()])
    assert all(isinstance(result, dict) for result in outcomes)
    assert outcomes[0] == outcomes[1]
    assert row(seeded_db)["reserved"] == 20
    after = counts(seeded_db)
    assert after["reservations"] == before["reservations"] + 1
    assert after["audit_events"] == before["audit_events"] + 1


def test_concurrent_orders_cannot_sell_more_than_on_hand(seeded_db):
    outcomes = compete(seeded_db, [
        request(key="hold-A", order="A", quantity=40),
        request(key="hold-B", order="B", quantity=30),
    ])
    assert sum(isinstance(result, dict) for result in outcomes) == 1
    assert sum(isinstance(result, Conflict) for result in outcomes) == 1
    inventory = row(seeded_db)
    assert inventory["reserved"] in (30, 40)
    assert inventory["available_to_promise"] == 60 - inventory["reserved"]
    assert inventory["version"] == 2
    assert counts(seeded_db)["reservations"] == 1


def test_concurrent_holds_cannot_exceed_one_order(seeded_db):
    outcomes = compete(seeded_db, [
        request(key="hold-A", quantity=30), request(key="hold-B", quantity=30),
    ])
    assert sum(isinstance(result, dict) for result in outcomes) == 1
    assert sum(isinstance(result, InvalidReservation) for result in outcomes) == 1
    assert row(seeded_db)["reserved"] == 30
    with seeded_db.connect() as conn:
        assert conn.execute("SELECT sum(quantity) AS n FROM reservations WHERE order_id='A'").fetchone()["n"] == 30


def test_read_api_uses_database_and_has_no_write_routes(seeded_db, monkeypatch):
    monkeypatch.setenv("FLEXSETU_MODE", "offline")
    with TestClient(create_app(database=seeded_db)) as client:
        assert client.get("/readyz").status_code == 200
        incidents = client.get("/v1/incidents").json()["items"]
        assert len(incidents) == 1
        incident_id = incidents[0]["id"]
        assert client.get(f"/v1/incidents/{incident_id}").status_code == 200
        orders = client.get(f"/v1/incidents/{incident_id}/orders").json()["items"]
        assert {order["id"] for order in orders} == {"A", "B", "C"}
        inventory = client.get("/v1/inventory").json()["items"][0]
        assert inventory["version"] == 1
        assert inventory["available_to_promise"] == 60
        assert client.get("/v1/inventory/snapshots").json()["items"]
        assert client.get("/v1/orders?limit=1&offset=1").json()["items"][0]["id"] == "B"
        assert client.get("/v1/orders?limit=101").status_code == 422
        assert client.get("/v1/orders?offset=-1").status_code == 422
        assert client.get("/v1/incidents/MISSING").status_code == 404
        assert client.get("/v1/incidents/MISSING/orders").status_code == 404
        for path in ("/v1/orders", "/v1/inventory", "/v1/reservations", "/v1/consents"):
            assert client.post(path, json={}).status_code in (404, 405)
