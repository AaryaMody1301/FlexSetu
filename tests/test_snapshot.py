"""Real PostgreSQL repeatable reads, reservation ownership and no mutations."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from flexsetu.database import Database
from flexsetu.errors import NotFound
from flexsetu.reservations import reserve_stock
from flexsetu.snapshot import SnapshotRequest, load_snapshot

pytestmark=pytest.mark.postgres


def request(incident_id=None):
    return SnapshotRequest(incident_id=incident_id,buckets=["2026-12-01T18:00:00Z","2026-12-02T18:00:00Z"])


def hold(db):
    return reserve_stock(db,dict(idempotency_key="snapshot-hold",items=[dict(order_id="A",quantity=20,
        expected_order_version=1,expected_inventory_version=1)]))


def test_snapshot_preserves_original_and_consent(seeded_db):
    with seeded_db.connect() as c:
        before=c.execute("SELECT * FROM orders ORDER BY id").fetchall()
        audits=c.execute("SELECT count(*) n FROM audit_events").fetchone()["n"]
    s=load_snapshot(seeded_db,request("INC-SHORTAGE-001"))
    assert sum(o.remaining for o in s.orders)==100
    assert sum(l.quantity for l in s.supply if l.status=="ON_HAND")==60
    assert sum(l.quantity for l in s.supply if l.status=="CONFIRMED")==40
    assert not s.hypothetical and all(o.recorded is None for o in s.orders)
    assert s.source_versions["order:A"]==1 and s.source_versions["postgres_snapshot"]
    with seeded_db.connect() as c:
        assert c.execute("SELECT * FROM orders ORDER BY id").fetchall()==before
        assert c.execute("SELECT count(*) n FROM audit_events").fetchone()["n"]==audits
        assert c.execute("SELECT count(*) n FROM consents").fetchone()["n"]==0


def test_holds_are_owned_supply_and_never_deliveries(seeded_db):
    hold(seeded_db)
    s=load_snapshot(seeded_db,request())
    assert sum(l.quantity for l in s.supply if l.status=="ON_HAND")==60
    assert sum(l.quantity for l in s.supply if l.reserved_for is None and l.status=="ON_HAND")==40
    assert sum(l.quantity for l in s.supply if l.reserved_for=="A")==20
    assert next(o for o in s.orders if o.id=="A").remaining==40
    assert s.source_versions["inventory:DEMO-BEARING-001:WH-DEMO"]==2


def test_snapshot_rejects_inconsistent_owner_sql(seeded_db):
    with seeded_db.connect() as c: c.execute("UPDATE inventory SET reserved=1")
    with pytest.raises(ValueError,match="reconciled"): load_snapshot(seeded_db,request())


def test_missing_incident(seeded_db):
    with pytest.raises(NotFound): load_snapshot(seeded_db,request("missing"))


def test_received_metadata_is_not_counted_twice(seeded_db):
    with seeded_db.connect() as c: c.execute("UPDATE supply_events SET status='RECEIVED'")
    s=load_snapshot(seeded_db,request())
    assert len(s.supply)==1 and s.supply[0].quantity==60


def test_repeatable_read_during_concurrent_hold(seeded_db):
    """Commit a hold after first snapshot read, before reading inventory/holds."""
    class ConnectionProxy:
        def __init__(self,connection): self.c=connection; self.fired=False
        def __enter__(self): self.c.__enter__(); return self
        def __exit__(self,*args): return self.c.__exit__(*args)
        def transaction(self): return self.c.transaction()
        def execute(self,query,params=None):
            result=self.c.execute(query,params)
            if "pg_current_snapshot" in query and not self.fired:
                self.fired=True
                with ThreadPoolExecutor(max_workers=1) as pool: pool.submit(hold,seeded_db).result(timeout=5)
            return result
    class ProxyDB:
        def connect(self): return ConnectionProxy(seeded_db.connect())
    old=load_snapshot(ProxyDB(),request())
    fresh=load_snapshot(seeded_db,request())
    assert old.source_versions["inventory:DEMO-BEARING-001:WH-DEMO"]==1
    assert not any(l.reserved_for for l in old.supply)
    assert fresh.source_versions["inventory:DEMO-BEARING-001:WH-DEMO"]==2
    assert any(l.reserved_for=="A" for l in fresh.supply)
