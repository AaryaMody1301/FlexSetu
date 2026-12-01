"""Importer validation runs without a database or any external service."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from flexsetu.importing import import_dataset, load_dataset
from flexsetu.schemas import SyntheticDataset, canonical_dataset

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "phase1_shortage_001.json"


@pytest.fixture
def dataset():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_fixture_represents_original_orders_without_consent(dataset):
    validated = load_dataset(FIXTURE)
    assert validated.dataset_id == "shortage_001"
    assert validated.synthetic is True
    assert sum(row.quantity for row in validated.orders) == 100
    assert sum(row.on_hand for row in validated.inventory) == 60
    assert sum(row.quantity for row in validated.supply_events) == 40
    assert all(row.original_due_at.utcoffset().total_seconds() == 0 for row in validated.orders)
    assert "consent" not in canonical_dataset(validated).lower()
    assert SyntheticDataset.model_validate(dataset).model_dump() == validated.model_dump()


@pytest.mark.parametrize("value", [-1, 1.5, True, False, "20", 2_147_483_648, None])
@pytest.mark.parametrize("collection,field", [("inventory", "on_hand"), ("orders", "quantity"),
                                                ("supply_events", "quantity")])
def test_quantity_types_and_bounds_are_strict(dataset, value, collection, field):
    dataset[collection][0][field] = value
    with pytest.raises(ValidationError):
        SyntheticDataset.model_validate(dataset)


@pytest.mark.parametrize("collection", ["orders", "supply_events"])
def test_order_and_supply_quantities_cannot_be_zero(dataset, collection):
    dataset[collection][0]["quantity"] = 0
    with pytest.raises(ValidationError):
        SyntheticDataset.model_validate(dataset)


def test_zero_inventory_is_valid(dataset):
    dataset["inventory"][0]["on_hand"] = 0
    assert SyntheticDataset.model_validate(dataset).inventory[0].on_hand == 0


@pytest.mark.parametrize("value", [False, 1, 0, "true", None])
def test_synthetic_flag_is_explicit_boolean_true(dataset, value):
    dataset["synthetic"] = value
    with pytest.raises(ValidationError):
        SyntheticDataset.model_validate(dataset)


@pytest.mark.parametrize("value", ["", " ", "A/B", "A' OR 1=1", "A" * 65, 17])
def test_invalid_identifier_rejected(dataset, value):
    dataset["orders"][0]["id"] = value
    with pytest.raises(ValidationError):
        SyntheticDataset.model_validate(dataset)


@pytest.mark.parametrize("value", ["", "   ", 123, "A" * 201])
def test_invalid_name_rejected(dataset, value):
    dataset["customers"][0]["name"] = value
    with pytest.raises(ValidationError):
        SyntheticDataset.model_validate(dataset)


@pytest.mark.parametrize("value", ["2026-12-01", "2026-12-01T08:00:00", "0", 0,
                                   True, "not-a-date", datetime(2026, 12, 1)])
@pytest.mark.parametrize("collection,field", [("orders", "original_due_at"),
                                               ("inventory", "observed_at"),
                                               ("supply_events", "arrival_at"),
                                               ("incidents", "detected_at")])
def test_timestamps_require_explicit_timezone(dataset, value, collection, field):
    dataset[collection][0][field] = value
    with pytest.raises(ValidationError):
        SyntheticDataset.model_validate(dataset)


def test_timezone_normalization_is_reproducible(dataset):
    first = SyntheticDataset.model_validate(dataset)
    dataset["orders"][0]["original_due_at"] = "2026-12-01T23:30:00+05:30"
    second = SyntheticDataset.model_validate(dataset)
    assert second.orders[0].original_due_at == datetime(2026, 12, 1, 18, tzinfo=timezone.utc)
    assert canonical_dataset(first) == canonical_dataset(second)


@pytest.mark.parametrize("collection", ["warehouses", "skus", "customers", "orders", "inventory",
                                      "supply_events", "incidents"])
def test_duplicate_records_rejected(dataset, collection):
    dataset[collection].append(deepcopy(dataset[collection][0]))
    with pytest.raises(ValidationError, match="duplicate"):
        SyntheticDataset.model_validate(dataset)


def test_duplicate_source_identity_rejected_even_with_new_id(dataset):
    duplicate = deepcopy(dataset["supply_events"][0])
    duplicate["id"] = "SUPPLY-OTHER"
    dataset["supply_events"].append(duplicate)
    with pytest.raises(ValidationError, match="duplicate supply identities"):
        SyntheticDataset.model_validate(dataset)


@pytest.mark.parametrize("collection,field", [("orders", "customer_id"), ("orders", "sku_id"),
                                               ("orders", "warehouse_id"), ("inventory", "sku_id"),
                                               ("inventory", "warehouse_id"), ("supply_events", "sku_id"),
                                               ("supply_events", "warehouse_id"),
                                               ("incidents", "source_event_id")])
def test_unknown_references_rejected(dataset, collection, field):
    dataset[collection][0][field] = "UNKNOWN"
    with pytest.raises(ValidationError, match="unknown"):
        SyntheticDataset.model_validate(dataset)


def test_missing_inventory_for_order_rejected(dataset):
    dataset["warehouses"].append({"id": "WH-OTHER", "name": "Other synthetic warehouse"})
    dataset["orders"][0]["warehouse_id"] = "WH-OTHER"
    with pytest.raises(ValidationError, match="requires an inventory record"):
        SyntheticDataset.model_validate(dataset)


@pytest.mark.parametrize("order_ids", [["A", "A"], ["UNKNOWN"], []])
def test_bad_incident_order_links_rejected(dataset, order_ids):
    dataset["incidents"][0]["order_ids"] = order_ids
    with pytest.raises(ValidationError):
        SyntheticDataset.model_validate(dataset)


def test_incident_cannot_link_unrelated_supply(dataset):
    dataset["warehouses"].append({"id": "WH-OTHER", "name": "Other synthetic warehouse"})
    dataset["supply_events"][0]["warehouse_id"] = "WH-OTHER"
    with pytest.raises(ValidationError, match="must match the supply"):
        SyntheticDataset.model_validate(dataset)


@pytest.mark.parametrize("collection,field", [("orders", "confirmed_min_today"),
                                               ("inventory", "reserved"),
                                               ("orders", "version")])
def test_unapproved_extra_fields_are_not_silently_accepted(dataset, collection, field):
    dataset[collection][0][field] = 20
    with pytest.raises(ValidationError, match="Extra inputs"):
        SyntheticDataset.model_validate(dataset)


def test_import_does_not_accept_consent_records(dataset):
    dataset["consents"] = []
    with pytest.raises(ValidationError, match="Extra inputs"):
        SyntheticDataset.model_validate(dataset)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_terms_rejected_before_database(dataset, value):
    dataset["orders"][0]["original_terms"]["cost"] = value
    with pytest.raises(ValidationError):
        SyntheticDataset.model_validate(dataset)


def test_load_rejects_duplicate_json_keys(tmp_path):
    path = tmp_path / "duplicate.json"
    path.write_text('{"synthetic":false,"synthetic":true}', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate JSON"):
        load_dataset(path)


class NoDatabase:
    def connect(self):
        pytest.fail("Invalid import must be rejected before connecting to the database")


def test_invalid_import_never_opens_database(dataset):
    dataset["orders"][-1]["quantity"] = True
    with pytest.raises(ValidationError):
        import_dataset(NoDatabase(), dataset)


def test_mutated_model_input_is_revalidated(dataset):
    validated = SyntheticDataset.model_validate(dataset)
    validated.orders.append(validated.orders[0])
    with pytest.raises(ValidationError, match="duplicate"):
        import_dataset(NoDatabase(), validated)
