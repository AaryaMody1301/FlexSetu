"""Read-only PostgreSQL -> versioned planning projection; no inferred preferences."""
from hashlib import sha256
import json
from typing import Self

from pydantic import Field, model_validator

from flexsetu.database import Database
from flexsetu.errors import NotFound
from flexsetu.planning import Contract, PlanningOrder, Route, Scenario, SupplyLot
from flexsetu.schemas import Identifier, UtcTimestamp


class SnapshotRequest(Contract):
    incident_id: Identifier | None = None
    buckets: tuple[UtcTimestamp, ...] = Field(min_length=1,max_length=24)

    @model_validator(mode="after")
    def horizon(self) -> Self:
        if any(a>=b for a,b in zip(self.buckets,self.buckets[1:])):
            raise ValueError("buckets must increase strictly")
        if (self.buckets[-1]-self.buckets[0]).total_seconds()>31*86400:
            raise ValueError("horizon exceeds 31 days")
        return self


def load_snapshot(db: Database, request: SnapshotRequest) -> Scenario:
    request=SnapshotRequest.model_validate(request.model_dump())
    with db.connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return project_snapshot(conn, request)


def project_snapshot(conn, request: SnapshotRequest, *, include_supply_ids=False) -> Scenario:
    """Project an already consistent/locked transaction; caller owns isolation."""
    transaction=conn.execute("SELECT pg_current_snapshot()::text AS snapshot").fetchone()["snapshot"]
    if request.incident_id is not None:
        if conn.execute("SELECT id FROM incidents WHERE id=%s",(request.incident_id,)).fetchone() is None:
            raise NotFound("Planning incident not found.")
        orders=conn.execute("""SELECT o.* FROM orders o JOIN incident_orders io ON o.id=io.order_id
            WHERE io.incident_id=%s ORDER BY o.id LIMIT 31""",(request.incident_id,)).fetchall()
    else:
        orders=conn.execute("SELECT * FROM orders ORDER BY id LIMIT 31").fetchall()
    inventory=conn.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id LIMIT 81").fetchall()
    supplies=conn.execute("SELECT * FROM supply_events ORDER BY id LIMIT 81").fetchall()
    holds=conn.execute("""SELECT order_id,sku_id,warehouse_id,SUM(quantity)::bigint AS quantity,
        MAX(id) AS last_id FROM reservations GROUP BY order_id,sku_id,warehouse_id
        ORDER BY order_id,sku_id,warehouse_id LIMIT 501""").fetchall()
    if not orders or len(orders)>30 or len(inventory)>80 or len(supplies)>80 or len(holds)>500:
        raise ValueError("Snapshot empty or exceeds bounded planning limits; narrow the dataset.")
    sources={"postgres_snapshot":transaction}
    lots=[]
    ids={o["id"] for o in orders}
    for index,row in enumerate(inventory):
        key=(row["sku_id"],row["warehouse_id"])
        matching=[h for h in holds if (h["sku_id"],h["warehouse_id"])==key]
        if sum(h["quantity"] for h in matching)!=row["reserved"]:
            raise ValueError("Inventory holds cannot be reconciled; escalate for operator review.")
        sources[f"inventory:{key[0]}:{key[1]}"]=row["version"]
        lots.append(SupplyLot(id=f"stock-{index}",sku=key[0],warehouse=key[1],
            quantity=row["on_hand"]-row["reserved"],available_bucket=0,status="ON_HAND",version=row["version"]))
        for n,hold in enumerate(matching):
            sources[f"hold:{hold['order_id']}:{index}"]=f"{hold['last_id']}:{hold['quantity']}"
            if hold["order_id"] in ids:
                lots.append(SupplyLot(id=f"held-{index}-{n}",sku=key[0],warehouse=key[1],
                    quantity=hold["quantity"],available_bucket=0,status="ON_HAND",
                    reserved_for=hold["order_id"],version=row["version"]))
    for i,s in enumerate(supplies):
        sources[f"supply:{s['id']}"]=s["version"]
        if include_supply_ids:
            sources[f"supply_lot:incoming-{i}"]=s["id"]
        bucket=next((i for i,t in enumerate(request.buckets) if t>=s["arrival_at"]),None)
        # RECEIVED is already on hand; never count the same receipt twice.
        if bucket is None or s["status"]=="RECEIVED":
            continue
        status={"CONFIRMED":"CONFIRMED","CANCELLED":"CANCELLED"}.get(s["status"],"UNCERTAIN")
        lots.append(SupplyLot(id=f"incoming-{i}",sku=s["sku_id"],warehouse=s["warehouse_id"],
            quantity=s["quantity"],available_bucket=bucket,status=status,version=s["version"]))
    projected=[]
    for o in orders:
        sources[f"order:{o['id']}"]=o["version"]
        projected.append(PlanningOrder(id=o["id"],customer_id=o["customer_id"],sku=o["sku_id"],
            warehouse=o["warehouse_id"],quantity=o["quantity"],original_due_at=o["original_due_at"],
            created_at=o["created_at"]))
    warehouses=sorted({o.warehouse for o in projected})
    digest=sha256(json.dumps({"versions":sources,"orders":orders,"inventory":inventory,
        "supply":supplies,"holds":holds},sort_keys=True,default=str).encode()).hexdigest()
    return Scenario(id=request.incident_id or "database-snapshot",snapshot_id=digest,
        source_versions=sources,buckets=request.buckets,orders=tuple(projected),supply=tuple(lots),
        routes=tuple(Route(id=f"local-{i}",origin=w,destination=w,
            capacity=(100_000,)*len(request.buckets)) for i,w in enumerate(warehouses)),
        assumptions=("Read-only REPEATABLE READ PostgreSQL projection.",
            "Phase 1 records no deliveries; held stock remains undelivered demand and is eligible only for its owner.",
            "No recorded preference inferred from original_terms, revisions or hypothetical fixture minima.",
            "Local route has zero modeled lead time and 100000-unit bucket capacity; configure explicit routes for other transport.",
            "ON_HAND is projected into the first planning bucket; confirmed supply rounded up to the next bucket."))
