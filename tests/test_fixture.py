"""Check arithmetic of the pitch example, not optimization performance."""
import json
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "shortage_001.json"


def test_illustrative_plans_conserve_supply_and_demand():
    scenario = json.loads(FIXTURE.read_text(encoding="utf-8"))
    orders = {order["order_id"]: order for order in scenario["orders"]}
    for plan in scenario["illustrative_plans"].values():
        assert set(plan) == set(orders)
        assert sum(v[0] for v in plan.values()) == scenario["available_units_today"]
        assert sum(v[1] for v in plan.values()) == scenario["planned_replenishment_tomorrow"]
        for order_id, amounts in plan.items():
            assert all(type(n) is int and n >= 0 for n in amounts)
            assert sum(amounts) == orders[order_id]["ordered_units"]


def test_customer_minima_vs_original_delivery_performance():
    scenario = json.loads(FIXTURE.read_text(encoding="utf-8"))
    orders = {order["order_id"]: order for order in scenario["orders"]}
    baseline, proposed = (scenario["illustrative_plans"][key] for key in ("first_come", "consent_aware"))
    def minima_met(plan):
        return sum(plan[k][0] >= o["example_confirmed_min_today"] for k, o in orders.items())
    assert minima_met(baseline) == 2
    assert minima_met(proposed) == 3
    assert sum(v[0] for v in baseline.values()) == sum(v[0] for v in proposed.values()) == 60
    assert sum(o["ordered_units"] for o in orders.values()) == 100
