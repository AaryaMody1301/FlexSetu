"""Optional fairness is verified against plain integer exhaustive reference cases."""
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
import json
import random

from ortools.sat.python import cp_model
from pydantic import ValidationError
import pytest

from flexsetu.optimizer import solve
from flexsetu.planning import ModelConfig, PlanningOrder, Preference, Route, Scenario, SupplyLot
from flexsetu.validation import FAIRNESS_OBJECTIVE, OBJECTIVES, objective_names, objective_breakdown


NOW = datetime(2026, 12, 1, 18, tzinfo=timezone.utc)


def case(quantities=(2, 2, 4), stock=4, customers=("first", "first", "second"),
         minima=None, weights=None, fairness=True):
    minima = quantities if minima is None else minima
    weights = (1,) * len(quantities) if weights is None else weights
    return Scenario(
        id="fairness-test", snapshot_id="synthetic-v1", buckets=(NOW,),
        config=ModelConfig(fairness="minimax_customer_shortfall" if fairness else "none"),
        orders=tuple(PlanningOrder(
            id=f"order-{i:02d}", customer_id=customer, sku="SKU", warehouse="WH",
            quantity=quantity, original_due_at=NOW, created_at=NOW, priority=weight,
            recorded=Preference(minimum=minimum),
        ) for i,(quantity,customer,minimum,weight) in enumerate(zip(quantities,customers,minima,weights))),
        supply=(SupplyLot(id="stock", sku="SKU", warehouse="WH", quantity=stock,
                          available_bucket=0, status="ON_HAND"),),
        routes=(Route(id="local", origin="WH", destination="WH", capacity=(stock,)),),
    )


def independent_values(scenario, delivered):
    """No optimizer arc generation or objective helpers in the reference."""
    shortfalls = []
    customer_minima = {}
    customer_unmet = {}
    for order,quantity in zip(scenario.orders, delivered):
        minimum=order.recorded.minimum
        shortfall=max(0, minimum-quantity)
        shortfalls.append(order.priority*shortfall)
        customer_minima[order.customer_id]=customer_minima.get(order.customer_id,0)+minimum
        customer_unmet[order.customer_id]=customer_unmet.get(order.customer_id,0)+shortfall
    fairness=max(((10_000*customer_unmet[c]+m-1)//m
                  for c,m in customer_minima.items() if m), default=0)
    unfilled=sum(o.quantity-q for o,q in zip(scenario.orders,delivered))
    # This reference uses one lot, route and bucket, with nonzero order demand.
    tie=sum((index+1)*quantity for index,quantity in enumerate(delivered))
    return sum(shortfalls),fairness,unfilled,unfilled,0,0,0,tie


def test_fairness_reduces_worst_customer_shortfall_after_fixing_primary_objective():
    legacy=solve(case(fairness=False))
    fair=solve(case())
    assert legacy.solver.status==fair.solver.status=="OPTIMAL"
    assert legacy.objectives["weighted_minimum_shortfall"]==fair.objectives["weighted_minimum_shortfall"]==4
    legacy_deliveries=tuple(sum(a.quantity for a in legacy.allocations if a.order_id==o.id)
                            for o in legacy.scenario.orders)
    assert independent_values(legacy.scenario,legacy_deliveries)[1]==10_000
    assert fair.objectives[FAIRNESS_OBJECTIVE]==5_000
    # Fairness trades the final deterministic rank objective for distribution;
    # there is no claim that every objective improves together.
    assert fair.objectives["tie_break"]>legacy.objectives["tie_break"]
    assert not fair.authorized_for_execution
    assert [stage.name for stage in fair.solver.stages]==list(objective_names(fair.scenario))


def test_default_hierarchy_and_legacy_input_fingerprint_are_unchanged():
    scenario=case(fairness=False)
    assert "fairness" not in scenario.model_dump(mode="json")["config"]
    data=scenario.model_dump(mode="json")
    assert data["config"]=={
        "max_seconds":2.0,"deterministic_time":0.2,"seed":0,"model_version":"lexicographic-v1"}
    old_hash=sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    assert scenario.fingerprint==old_hash
    result=solve(scenario)
    assert tuple(result.objectives)==OBJECTIVES
    assert len(result.solver.stages)==7
    opted=case()
    assert opted.config.model_dump()["fairness"]=="minimax_customer_shortfall"
    assert opted.fingerprint!=scenario.fingerprint


def test_independent_recomputation_aggregates_minima_per_customer_not_per_order():
    scenario=case(quantities=(3,1,2),stock=3)
    result=solve(scenario)
    quantities=tuple(sum(a.quantity for a in result.allocations if a.order_id==o.id)
                     for o in scenario.orders)
    assert result.objectives[FAIRNESS_OBJECTIVE]==independent_values(scenario,quantities)[1]
    # First customer's order count is two, but its denominator is four units.
    assert result.objectives[FAIRNESS_OBJECTIVE]==5_000


@pytest.mark.parametrize("minima",[(0,0,0),(0,0,4),(2,0,4)])
def test_zero_minima_have_zero_burden_and_never_divide_by_zero(minima):
    scenario=case(minima=minima)
    result=solve(scenario)
    assert result.solver.status=="OPTIMAL" and result.validation.valid
    quantities=tuple(sum(a.quantity for a in result.allocations if a.order_id==o.id)
                     for o in scenario.orders)
    assert result.objectives[FAIRNESS_OBJECTIVE]==independent_values(scenario,quantities)[1]
    if not any(minima):
        assert result.objectives[FAIRNESS_OBJECTIVE]==0


def test_fairness_cannot_trade_away_weighted_priority_optimum():
    scenario=case(quantities=(2,2),stock=2,customers=("first","second"),weights=(3,1))
    result=solve(scenario)
    assert result.objectives["weighted_minimum_shortfall"]==2
    assert result.objectives[FAIRNESS_OBJECTIVE]==10_000
    assert {a.order_id for a in result.allocations}=={"order-00"}


def test_ceiling_is_exact_integer_basis_points():
    scenario=case(quantities=(3,3),stock=4,customers=("first","second"))
    result=solve(scenario)
    assert result.solver.status=="OPTIMAL"
    assert result.objectives[FAIRNESS_OBJECTIVE]==3334
    assert result.objectives==objective_breakdown(scenario,result.allocations) | {
        "tie_break":result.objectives["tie_break"]}


def test_small_seeded_exhaustive_reference_matches_all_eight_objectives():
    rng=random.Random(20261210)
    for _ in range(25):
        quantities=tuple(rng.randint(1,3) for _ in range(3))
        minima=tuple(rng.randint(0,q) for q in quantities)
        stock=rng.randint(0,sum(quantities))
        weights=tuple(rng.randint(1,3) for _ in quantities)
        scenario=case(quantities=quantities,minima=minima,stock=stock,weights=weights)
        expected=min(independent_values(scenario,values)
                     for values in product(*(range(q+1) for q in quantities)) if sum(values)<=stock)
        result=solve(scenario)
        assert result.solver.status=="OPTIMAL" and result.validation.valid
        # With zero stock no eligible arc exists, so the tie objective is zero.
        assert tuple(result.objectives[name] for name in objective_names(scenario))==expected


def test_large_allowed_minima_stay_inside_integer_bounds():
    scenario=case(quantities=(100_000,)*30,stock=100_000,customers=("one-customer",)*30)
    result=solve(scenario)
    assert result.solver.status=="OPTIMAL" and result.validation.valid
    assert result.objectives[FAIRNESS_OBJECTIVE]==9667


def test_fairness_repeated_execution_is_deterministic():
    results=[solve(case()) for _ in range(3)]
    assert all(p.solver.status=="OPTIMAL" for p in results)
    assert results[0].allocations==results[1].allocations==results[2].allocations
    assert results[0].objectives==results[1].objectives==results[2].objectives


def test_later_unknown_on_fairness_stage_preserves_feasible_primary_incumbent(monkeypatch):
    original=cp_model.CpSolver.solve
    calls=[]
    def bounded(self,model):
        calls.append(1)
        return original(self,model) if len(calls)==1 else cp_model.UNKNOWN
    monkeypatch.setattr(cp_model.CpSolver,"solve",bounded)
    result=solve(case())
    assert result.solver.status=="FEASIBLE" and result.validation.valid
    assert result.solver.stages[-1].name==FAIRNESS_OBJECTIVE
    assert result.solver.stages[-1].status=="UNKNOWN"


def test_unsupported_fairness_policy_is_rejected():
    with pytest.raises(ValidationError):
        ModelConfig(fairness="equal-customer-authorization")
