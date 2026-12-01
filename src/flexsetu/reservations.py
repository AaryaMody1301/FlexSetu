"""Internal inventory holds. No delivery terms, consent or customer orders change."""
from collections import defaultdict
from hashlib import sha256
import json
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from psycopg.types.json import Jsonb

from flexsetu.database import Database
from flexsetu.errors import Conflict, InvalidReservation, NotFound

Identifier = Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
PositiveInt = Annotated[int, Field(strict=True, gt=0, le=2147483647)]


class ReservationItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    order_id: Identifier
    quantity: PositiveInt
    expected_order_version: PositiveInt
    expected_inventory_version: PositiveInt


class ReservationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    idempotency_key: Identifier
    actor: Identifier = "local-operator"
    items: list[ReservationItem] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def distinct_orders(self) -> Self:
        if len({item.order_id for item in self.items}) != len(self.items):
            raise ValueError("An order may appear only once in a reservation request.")
        return self


def reserve_stock(db: Database, request: ReservationRequest | dict) -> dict:
    """Commit a batch or nothing, using original order terms and on-hand stock.

    Lock order: request identity, sorted orders, then sorted (SKU, warehouse).
    Same-key concurrent retries wait for the first transaction; they never retry
    the stock mutation. No network or model work occurs while locks are held.
    This is a trusted local service primitive, not an authorization endpoint.
    """
    request = ReservationRequest.model_validate(request)
    # Re-validate a copy so even a caller-mutated list cannot evade validation.
    request = ReservationRequest.model_validate(request.model_dump())
    items = sorted(request.items, key=lambda item: item.order_id)
    payload = {"actor": request.actor, "items": [item.model_dump() for item in items]}
    fingerprint = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    with db.connect() as conn, conn.transaction():
        inserted = conn.execute(
            """INSERT INTO reservation_requests (idempotency_key, payload_hash)
               VALUES (%s, %s) ON CONFLICT (idempotency_key) DO NOTHING
               RETURNING idempotency_key""", (request.idempotency_key, fingerprint)
        ).fetchone()
        if inserted is None:
            previous = conn.execute(
                "SELECT payload_hash, result FROM reservation_requests WHERE idempotency_key=%s",
                (request.idempotency_key,),
            ).fetchone()
            if previous["payload_hash"] != fingerprint:
                raise Conflict("Idempotency key already belongs to different reservation content.")
            if previous["result"] is None:
                raise Conflict("Reservation is incomplete and requires operator reconciliation.")
            return previous["result"]

        orders = {}
        for item in items:
            order = conn.execute("SELECT * FROM orders WHERE id=%s FOR UPDATE", (item.order_id,)).fetchone()
            if order is None:
                raise NotFound("Reservation refers to an unknown order.")
            if order["version"] != item.expected_order_version:
                raise Conflict("Order version is stale; refresh the proposal.")
            already = conn.execute(
                "SELECT COALESCE(SUM(quantity), 0) AS total FROM reservations WHERE order_id=%s",
                (item.order_id,),
            ).fetchone()["total"]
            if already + item.quantity > order["quantity"]:
                raise InvalidReservation("Reservation exceeds the order's remaining unreserved units.")
            orders[item.order_id] = order

        totals = defaultdict(int)
        expected_versions = {}
        for item in items:
            order = orders[item.order_id]
            key = (order["sku_id"], order["warehouse_id"])
            totals[key] += item.quantity
            if key in expected_versions and expected_versions[key] != item.expected_inventory_version:
                raise InvalidReservation("Items sharing inventory must use the same expected version.")
            expected_versions[key] = item.expected_inventory_version

        inventory = []
        for key in sorted(totals):
            row = conn.execute(
                "SELECT * FROM inventory WHERE sku_id=%s AND warehouse_id=%s FOR UPDATE", key
            ).fetchone()
            if row is None:
                raise NotFound("No inventory record exists for the order's SKU and warehouse.")
            if row["version"] != expected_versions[key]:
                raise Conflict("Inventory version is stale; refresh the proposal.")
            if row["available_to_promise"] < totals[key]:
                raise InvalidReservation("Insufficient on-hand stock; future supply cannot back this hold.")
            if row["version"] == 2147483647:
                raise Conflict("Inventory version limit reached; operator intervention is required.")
            updated = conn.execute(
                """UPDATE inventory SET reserved=reserved+%s, version=version+1,
                   observed_at=clock_timestamp() WHERE sku_id=%s AND warehouse_id=%s
                   RETURNING sku_id,warehouse_id,on_hand,reserved,available_to_promise,version""",
                (totals[key], *key),
            ).fetchone()
            conn.execute(
                """INSERT INTO inventory_snapshots
                   (sku_id,warehouse_id,on_hand,reserved,version,observed_at)
                   SELECT sku_id,warehouse_id,on_hand,reserved,version,observed_at
                   FROM inventory WHERE sku_id=%s AND warehouse_id=%s""", key,
            )
            inventory.append(updated)

        versions = {(row["sku_id"], row["warehouse_id"]): row["version"] for row in inventory}
        allocations = []
        for item in items:
            order = orders[item.order_id]
            key = (order["sku_id"], order["warehouse_id"])
            conn.execute(
                """INSERT INTO reservations (request_key,order_id,sku_id,warehouse_id,quantity)
                   VALUES (%s,%s,%s,%s,%s)""",
                (request.idempotency_key, item.order_id, *key, item.quantity),
            )
            allocations.append({"order_id": item.order_id, "quantity": item.quantity,
                                "sku_id": key[0], "warehouse_id": key[1],
                                "inventory_version": versions[key]})

        result = {"idempotency_key": request.idempotency_key,
                  "allocations": allocations, "inventory": inventory}
        conn.execute(
            """INSERT INTO audit_events (actor,event_type,subject_type,subject_id,payload)
               VALUES (%s,'STOCK_RESERVED','reservation_request',%s,%s)""",
            (request.actor, request.idempotency_key, Jsonb(result)),
        )
        conn.execute("UPDATE reservation_requests SET result=%s WHERE idempotency_key=%s",
                     (Jsonb(result), request.idempotency_key))
        return result
