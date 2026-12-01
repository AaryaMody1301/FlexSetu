"""Atomic insert-only import; exact replays never reset stock or customer terms."""
from hashlib import sha256
import json
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg
from psycopg.types.json import Jsonb

from flexsetu.errors import Conflict
from flexsetu.schemas import SyntheticDataset, canonical_dataset

if TYPE_CHECKING:
    from flexsetu.database import Database


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def load_dataset(path: str | Path) -> SyntheticDataset:
    data = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys)
    return SyntheticDataset.model_validate(data)


def import_dataset(db: "Database", data: dict | SyntheticDataset) -> dict:
    # Revalidate model inputs as nested lists/dicts can still have been mutated.
    dataset = SyntheticDataset.model_validate(
        data.model_dump(mode="python") if isinstance(data, SyntheticDataset) else data
    )
    fingerprint = sha256(canonical_dataset(dataset).encode("utf-8")).hexdigest()
    counts = {name: len(getattr(dataset, name)) for name in (
        "warehouses", "skus", "customers", "inventory", "orders", "supply_events", "incidents"
    )}
    counts.update(order_revisions=len(dataset.orders), inventory_snapshots=len(dataset.inventory),
                  incident_orders=sum(len(row.order_ids) for row in dataset.incidents), consents=0)
    try:
        with db.connect() as conn, conn.transaction():
            inserted = conn.execute(
                "INSERT INTO import_batches (dataset_id, content_hash, counts) VALUES (%s,%s,%s) "
                "ON CONFLICT (dataset_id) DO NOTHING RETURNING dataset_id",
                (dataset.dataset_id, fingerprint, Jsonb(counts)),
            ).fetchone()
            if inserted is None:
                existing = conn.execute(
                    "SELECT content_hash, counts FROM import_batches WHERE dataset_id=%s",
                    (dataset.dataset_id,),
                ).fetchone()
                if existing["content_hash"] != fingerprint:
                    raise Conflict("Dataset identity already has different content")
                return {"dataset_id": dataset.dataset_id, "counts": existing["counts"], "replayed": True}
            for table, records in (("warehouses", dataset.warehouses), ("skus", dataset.skus),
                                   ("customers", dataset.customers)):
                # Table names come solely from this fixed tuple, never imported input.
                for record in records:
                    conn.execute(f"INSERT INTO {table} (id,name) VALUES (%s,%s)", (record.id, record.name))
            for row in dataset.inventory:
                conn.execute(
                    "INSERT INTO inventory (sku_id,warehouse_id,on_hand,observed_at) VALUES (%s,%s,%s,%s)",
                    (row.sku_id, row.warehouse_id, row.on_hand, row.observed_at),
                )
                conn.execute(
                    "INSERT INTO inventory_snapshots (sku_id,warehouse_id,on_hand,reserved,version,observed_at) "
                    "VALUES (%s,%s,%s,0,1,%s)",
                    (row.sku_id, row.warehouse_id, row.on_hand, row.observed_at),
                )
            for row in dataset.orders:
                conn.execute(
                    "INSERT INTO orders (id,customer_id,sku_id,warehouse_id,quantity,original_due_at,original_terms) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (row.id, row.customer_id, row.sku_id, row.warehouse_id, row.quantity,
                     row.original_due_at, Jsonb(row.original_terms)),
                )
                terms = {"quantity": row.quantity, "due_at": row.original_due_at.isoformat(),
                         "original_terms": row.original_terms}
                conn.execute("INSERT INTO order_revisions (order_id,version,terms) VALUES (%s,1,%s)",
                             (row.id, Jsonb(terms)))
            for row in dataset.supply_events:
                conn.execute(
                    "INSERT INTO supply_events (id,sku_id,warehouse_id,quantity,arrival_at,status,source,source_event_id) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (row.id, row.sku_id, row.warehouse_id, row.quantity, row.arrival_at,
                     row.status, row.source, row.source_event_id),
                )
            for row in dataset.incidents:
                conn.execute(
                    "INSERT INTO incidents (id,kind,source_event_id,detected_at) VALUES (%s,%s,%s,%s)",
                    (row.id, row.kind, row.source_event_id, row.detected_at),
                )
                for order_id in row.order_ids:
                    conn.execute("INSERT INTO incident_orders (incident_id,order_id) VALUES (%s,%s)",
                                 (row.id, order_id))
            conn.execute(
                "INSERT INTO audit_events (actor,event_type,subject_type,subject_id,payload) "
                "VALUES (%s,%s,%s,%s,%s)",
                ("synthetic-import", "DATASET_IMPORTED", "dataset", dataset.dataset_id,
                 Jsonb({"synthetic": True, "content_hash": fingerprint, "counts": counts})),
            )
        return {"dataset_id": dataset.dataset_id, "counts": counts, "replayed": False}
    except psycopg.IntegrityError as exc:
        raise Conflict("Import conflicts with existing records or database constraints") from exc
