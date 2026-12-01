"""Reject malformed stock-hold requests before any SQL runs."""
import pytest
from pydantic import ValidationError

from flexsetu.reservations import ReservationRequest


def item(**updates):
    return {"order_id": "A", "quantity": 20, "expected_order_version": 1,
            "expected_inventory_version": 1, **updates}


@pytest.mark.parametrize("quantity", [True, False, 0, -1, 1.5, "20", 2147483648])
def test_hold_quantity_is_a_bounded_strict_positive_integer(quantity):
    with pytest.raises(ValidationError):
        ReservationRequest(idempotency_key="hold_1", items=[item(quantity=quantity)])


@pytest.mark.parametrize("items", [[], [item(), item()], [item(expected_inventory_version=0)],
                                    [item(expected_order_version=True)]])
def test_invalid_batches(items):
    with pytest.raises(ValidationError):
        ReservationRequest(idempotency_key="hold_1", items=items)


def test_request_has_no_delivery_revision_or_consent_fields():
    with pytest.raises(ValidationError):
        ReservationRequest(idempotency_key="hold_1", items=[item()], consent=True)
