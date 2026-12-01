"""Strict, synthetic-only import contracts for the Phase 1 data foundation."""
from datetime import datetime, timezone
import json
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

Identifier = Annotated[
    str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
]
Name = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200)
]
Units = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]
PositiveUnits = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]


def _timestamp_input(value: object) -> object:
    # Reject epoch numbers, dates and booleans before datetime coercion.
    if not isinstance(value, (str, datetime)):
        raise ValueError("timestamps must be timezone-aware ISO 8601 strings or datetimes")
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("timestamps must use ISO 8601 format") from exc
    return value


UtcTimestamp = Annotated[
    AwareDatetime,
    BeforeValidator(_timestamp_input),
    AfterValidator(lambda value: value.astimezone(timezone.utc)),
]


def _synthetic_only(value: object) -> bool:
    if value is not True:
        raise ValueError("Phase 1 accepts synthetic datasets only")
    return True


class ImportRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NamedRecord(ImportRecord):
    id: Identifier
    name: Name


class InventoryInput(ImportRecord):
    sku_id: Identifier
    warehouse_id: Identifier
    on_hand: Units
    observed_at: UtcTimestamp


class OrderInput(ImportRecord):
    id: Identifier
    customer_id: Identifier
    sku_id: Identifier
    warehouse_id: Identifier
    quantity: PositiveUnits
    original_due_at: UtcTimestamp
    original_terms: dict[str, JsonValue]


class SupplyInput(ImportRecord):
    id: Identifier
    sku_id: Identifier
    warehouse_id: Identifier
    quantity: PositiveUnits
    arrival_at: UtcTimestamp
    status: Literal["PLANNED", "CONFIRMED", "DELAYED", "CANCELLED", "RECEIVED"]
    source: Identifier
    source_event_id: Identifier


class IncidentInput(ImportRecord):
    id: Identifier
    kind: Literal["SHORTAGE", "SUPPLY_DELAY"]
    source_event_id: Identifier | None = None
    detected_at: UtcTimestamp
    order_ids: list[Identifier] = Field(min_length=1, max_length=10_000)


def _unique(values: list[object], label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate {label}")


class SyntheticDataset(ImportRecord):
    dataset_id: Identifier
    synthetic: Annotated[Literal[True], BeforeValidator(_synthetic_only)]
    warehouses: list[NamedRecord] = Field(min_length=1, max_length=10_000)
    skus: list[NamedRecord] = Field(min_length=1, max_length=10_000)
    customers: list[NamedRecord] = Field(min_length=1, max_length=10_000)
    inventory: list[InventoryInput] = Field(min_length=1, max_length=10_000)
    orders: list[OrderInput] = Field(min_length=1, max_length=10_000)
    supply_events: list[SupplyInput] = Field(default_factory=list, max_length=10_000)
    incidents: list[IncidentInput] = Field(default_factory=list, max_length=10_000)

    @model_validator(mode="after")
    def validate_links(self) -> Self:
        collections = {
            "warehouse IDs": self.warehouses,
            "SKU IDs": self.skus,
            "customer IDs": self.customers,
            "order IDs": self.orders,
            "supply IDs": self.supply_events,
            "incident IDs": self.incidents,
        }
        for label, records in collections.items():
            _unique([record.id for record in records], label)
        _unique([(row.sku_id, row.warehouse_id) for row in self.inventory], "inventory keys")
        _unique([(row.source, row.source_event_id) for row in self.supply_events], "supply identities")
        warehouse_ids = {row.id for row in self.warehouses}
        sku_ids = {row.id for row in self.skus}
        customer_ids = {row.id for row in self.customers}
        inventory_keys = {(row.sku_id, row.warehouse_id) for row in self.inventory}
        orders = {row.id: row for row in self.orders}
        supplies = {row.id: row for row in self.supply_events}
        for row in [*self.inventory, *self.orders, *self.supply_events]:
            if row.sku_id not in sku_ids or row.warehouse_id not in warehouse_ids:
                raise ValueError("unknown SKU or warehouse reference")
        for order in self.orders:
            if order.customer_id not in customer_ids:
                raise ValueError("unknown customer reference")
            if (order.sku_id, order.warehouse_id) not in inventory_keys:
                raise ValueError("order requires an inventory record, including zero stock")
        for incident in self.incidents:
            _unique(incident.order_ids, "incident order references")
            if any(order_id not in orders for order_id in incident.order_ids):
                raise ValueError("unknown incident order reference")
            if incident.source_event_id is not None:
                if incident.source_event_id not in supplies:
                    raise ValueError("unknown incident supply reference")
                supply = supplies[incident.source_event_id]
                if any(
                    (orders[order_id].sku_id, orders[order_id].warehouse_id)
                    != (supply.sku_id, supply.warehouse_id)
                    for order_id in incident.order_ids
                ):
                    raise ValueError("incident orders must match the supply SKU and warehouse")
        # PostgreSQL JSONB disallows NaN/Infinity; reject before opening a transaction.
        for order in self.orders:
            json.dumps(order.original_terms, allow_nan=False)
        return self


def canonical_dataset(dataset: SyntheticDataset) -> str:
    """Fingerprint normalized values, preserving list order as part of batch identity."""
    return json.dumps(dataset.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False)
