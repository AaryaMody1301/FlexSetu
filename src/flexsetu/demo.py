"""Load the published synthetic illustration without encoding its allocations."""
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from importlib.resources import files
import json

from flexsetu.planning import PlanningOrder, Preference, Route, Scenario, SupplyLot
from flexsetu.schemas import SyntheticDataset


@dataclass(frozen=True)
class DemoBundle:
    scenario: Scenario
    truth: dict[str, Preference]
    questions: tuple
    responses: dict[str, int | bool | str | None]


def minimum_questions(scenario: Scenario) -> tuple:
    """Public synthetic answer distributions, independent of held-out truth."""
    from flexsetu.negotiation import Question, QuestionOutcome

    return tuple(
        Question(
            id=f"minimum-{order.id}", order_id=order.id, kind="minimum",
            outcomes=tuple(QuestionOutcome(weight=1, value=value) for value in
                           sorted({order.remaining // 3, order.remaining // 2, order.remaining})),
            contact_cost=0,
        )
        for order in scenario.orders
    )


def demo_bundle(fixtures_dir: str | Path | None = None) -> DemoBundle:
    """Read both existing fixtures; keep evaluation truth out of planning inputs.

    An installed wheel can use an explicit directory containing the two fixtures.
    Source checkouts find ``fixtures`` relative to this module.
    """
    root = Path(fixtures_dir) if fixtures_dir is not None else Path(__file__).resolve().parents[2] / "fixtures"
    if fixtures_dir is None and not root.is_dir():
        root = files("flexsetu").joinpath("fixtures")
    illustrative_bytes = (root / "shortage_001.json").read_bytes()
    dataset_bytes = (root / "phase1_shortage_001.json").read_bytes()
    illustration = json.loads(illustrative_bytes)
    dataset = SyntheticDataset.model_validate_json(dataset_bytes)
    rows = {row["order_id"]: row for row in illustration["orders"]}
    if (set(rows) != {order.id for order in dataset.orders}
        or any(rows[order.id]["ordered_units"] != order.quantity for order in dataset.orders)
        or sum(row.on_hand for row in dataset.inventory) != illustration["available_units_today"]
        or sum(row.quantity for row in dataset.supply_events) != illustration["planned_replenishment_tomorrow"]):
        raise ValueError("demonstration fixtures disagree")
    deadline = min(order.original_due_at for order in dataset.orders)
    buckets = (deadline, deadline + timedelta(days=1))
    observed = min(row.observed_at for row in dataset.inventory)
    fingerprint = sha256(illustrative_bytes + dataset_bytes).hexdigest()
    scenario = Scenario(
        id=dataset.dataset_id,
        snapshot_id=f"fixtures-{fingerprint}",
        source_versions={"shortage_001.json": sha256(illustrative_bytes).hexdigest(),
                         "phase1_shortage_001.json": sha256(dataset_bytes).hexdigest()},
        buckets=buckets,
        orders=tuple(PlanningOrder(
            id=order.id, customer_id=order.customer_id, sku=order.sku_id,
            warehouse=order.warehouse_id, quantity=order.quantity,
            original_due_at=order.original_due_at,
            # Published fixture list order is the reproducible FCFS arrival order.
            created_at=observed + timedelta(seconds=index),
        ) for index, order in enumerate(dataset.orders)),
        supply=tuple(SupplyLot(id=f"inventory-{index}", sku=row.sku_id,
                              warehouse=row.warehouse_id, quantity=row.on_hand,
                              available_bucket=0, status="ON_HAND")
                     for index, row in enumerate(dataset.inventory)) + tuple(
            SupplyLot(id=row.id, sku=row.sku_id, warehouse=row.warehouse_id,
                      quantity=row.quantity,
                      available_bucket=next(index for index, at in enumerate(buckets) if at >= row.arrival_at),
                      status={"CONFIRMED":"CONFIRMED", "CANCELLED":"CANCELLED",
                              "RECEIVED":"RECEIVED"}.get(row.status,"UNCERTAIN"))
            for row in dataset.supply_events
        ),
        routes=tuple(Route(id=f"local-{row.id}", origin=row.id, destination=row.id,
                           capacity=(100_000, 100_000)) for row in dataset.warehouses),
        assumptions=(illustration["assumption"],
                     "List order establishes synthetic FCFS arrival order; zero lead local routes.",
                     "Partial deliveries and split shipments are planning conventions, never customer authorization.",
                     "The 40 tomorrow units are confirmed for this deterministic demonstration only.",
                     "Illustrative preferences are held-out synthetic evaluation truth, not consent."),
    )
    truth = {order.id: Preference(minimum=rows[order.id]["example_confirmed_min_today"],
                                 max_delay=1) for order in dataset.orders}
    questions = minimum_questions(scenario)
    responses = {question.id: truth[question.order_id].minimum for question in questions}
    return DemoBundle(scenario, truth, questions, responses)
