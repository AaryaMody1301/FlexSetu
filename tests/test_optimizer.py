"""Solver results are checked against enumeration and independent invariants."""
from datetime import datetime, timedelta, timezone
from itertools import product
import random

from ortools.sat.python import cp_model
from pydantic import ValidationError
import pytest

from flexsetu.optimizer import candidate_arcs, make_plan, solve
from flexsetu.planning import (
    Allocation, ModelConfig, PlanningOrder, Preference, Route, Scenario, SolverOutcome,
    SupplyLot,
)
from flexsetu.strategies import baseline
from flexsetu.validation import OBJECTIVES, objective_breakdown, validate_allocations

NOW=datetime(2026,12,1,18,tzinfo=timezone.utc)


def scenario(quantities=(40,30,30),stock=60,replenishment=40,minima=None,**updates):
    orders=tuple(PlanningOrder(id=chr(65+i),customer_id=f"C{i}",sku="SKU",warehouse="WH",
                              quantity=q,original_due_at=NOW,created_at=NOW+timedelta(seconds=i))
                 for i,q in enumerate(quantities))
    lots=(SupplyLot(id="onhand",sku="SKU",warehouse="WH",quantity=stock,available_bucket=0,status="ON_HAND"),
          SupplyLot(id="incoming",sku="SKU",warehouse="WH",quantity=replenishment,available_bucket=1,status="CONFIRMED"))
    return Scenario(id="test",snapshot_id="test-v1",buckets=(NOW,NOW+timedelta(days=1)),
                    orders=orders,supply=lots,routes=(Route(id="local",origin="WH",destination="WH",capacity=(1000,1000)),),
                    hypothetical={} if minima is None else {o.id:Preference(minimum=m) for o,m in zip(orders,minima)},
                    **updates)


def with_updates(s,**updates):
    return Scenario.model_validate(s.model_copy(update=updates).model_dump())


def test_actual_solver_independently_reproduces_demo_without_allocation_constants():
    s=scenario(minima=(20,10,30))
    plan=solve(s)
    assert plan.solver.status=="OPTIMAL"
    assert plan.validation.valid
    today={o.id:sum(a.quantity for a in plan.allocations if a.order_id==o.id and a.arrival_bucket==0) for o in s.orders}
    assert today=={"A":20,"B":10,"C":30}
    assert plan.objectives["weighted_minimum_shortfall"]==0
    assert plan.objectives["original_deadline_shortfall"]==40
    assert plan.objectives["unfulfilled"]==0
    assert not plan.authorized_for_execution
    assert all(stage.status=="OPTIMAL" for stage in plan.solver.stages)


def test_fcfs_reference_and_minimum_vs_original_fill():
    s=scenario(minima=(20,10,30))
    fcfs=baseline(s)
    aware=solve(s)
    today=lambda p:{o.id:sum(a.quantity for a in p.allocations if a.order_id==o.id and a.arrival_bucket==0) for o in s.orders}
    assert today(fcfs)=={"A":40,"B":20,"C":0}
    assert sum(today(fcfs).values())==sum(today(aware).values())==60
    assert sum(today(fcfs)[o.id]>=s.preference(o).minimum for o in s.orders)==2
    assert sum(today(aware)[o.id]>=s.preference(o).minimum for o in s.orders)==3


@pytest.mark.parametrize("stock,expected",[(0,100),(100,0),(40,60)])
def test_zero_full_partial_stock(stock,expected):
    s=scenario(stock=stock,replenishment=0)
    p=solve(s)
    assert p.solver.status=="OPTIMAL" and p.validation.valid
    assert sum(p.unfulfilled.values())==expected


def test_no_strategy_can_meet_minima_and_shortage_remains_visible():
    s=scenario(stock=1,replenishment=0,minima=(20,10,30))
    p=solve(s)
    assert p.objectives["weighted_minimum_shortfall"]==59
    assert sum(p.unfulfilled.values())==99


def test_no_benefit_when_inventory_is_sufficient():
    s=scenario(stock=100,replenishment=0,minima=(20,10,30))
    assert solve(s).objectives["weighted_minimum_shortfall"]==baseline(s).objectives["weighted_minimum_shortfall"]==0


@pytest.mark.parametrize("state",["UNCERTAIN","CANCELLED","RECEIVED"])
def test_ineligible_supply_is_not_guaranteed(state):
    s=scenario(stock=0)
    s=with_updates(s,supply=(s.supply[1].model_copy(update={"status":state}),))
    assert sum(solve(s).unfulfilled.values())==100


def test_future_supply_never_counts_before_arrival():
    p=solve(scenario(stock=0))
    assert all(a.dispatch_bucket==a.arrival_bucket==1 for a in p.allocations)
    assert p.objectives["original_deadline_shortfall"]==100


def test_reservations_are_eligible_only_for_owner_and_not_deliveries():
    s=scenario(stock=40,replenishment=0)
    s=with_updates(s,supply=(s.supply[0].model_copy(update={"reserved_for":"B","quantity":20}),))
    p=solve(s)
    assert p.validation.valid
    assert all(a.order_id=="B" for a in p.allocations)
    assert p.unfulfilled=={"A":40,"B":10,"C":30}


def test_route_capacity_and_lead_time():
    s=scenario(stock=100,replenishment=0)
    route=s.routes[0].model_copy(update={"lead_buckets":1,"capacity":(25,25)})
    s=with_updates(s,routes=(route,))
    p=solve(s)
    assert sum(a.quantity for a in p.allocations)==25
    assert all(a.dispatch_bucket==0 and a.arrival_bucket==1 for a in p.allocations)
    assert p.objectives["original_deadline_shortfall"]==100


def test_missing_route_cannot_transfer_stock():
    assert not solve(with_updates(scenario(),routes=())).allocations


def test_multiple_skus_warehouses_and_explicit_alternatives():
    s=scenario(quantities=(2,2),stock=0,replenishment=0)
    orders=(s.orders[0].model_copy(update={"candidate_warehouses":("OTHER",),"candidate_substitutes":("ALT",)}),
            s.orders[1].model_copy(update={"sku":"SECOND","warehouse":"OTHER"}))
    lots=(SupplyLot(id="alt",sku="ALT",warehouse="OTHER",quantity=2,available_bucket=0,status="ON_HAND"),
          SupplyLot(id="second",sku="SECOND",warehouse="OTHER",quantity=2,available_bucket=0,status="ON_HAND"))
    routes=(Route(id="cross",origin="OTHER",destination="WH",lead_buckets=1,capacity=(1,1)),
            Route(id="other",origin="OTHER",destination="OTHER",capacity=(2,2)))
    s=with_updates(s,orders=orders,supply=lots,routes=routes)
    assert solve(s).unfulfilled["A"]==2
    s=with_updates(s,hypothetical={"A":Preference(minimum=1,alternative_warehouses=("OTHER",),substitute_skus=("ALT",))})
    p=solve(s)
    assert p.validation.valid and p.unfulfilled=={"A":1,"B":0}


def test_mandatory_constraints_can_be_truly_infeasible():
    s=scenario(stock=0,replenishment=0)
    s=with_updates(s,orders=(s.orders[0].model_copy(update={"mandatory_original_units":1}),*s.orders[1:]))
    p=solve(s)
    assert p.solver.status=="INFEASIBLE"
    assert not p.allocations and not p.validation.valid
    assert baseline(s).solver.status=="UNKNOWN"  # Greedy cannot prove infeasibility.


@pytest.mark.parametrize("code,name",[(cp_model.UNKNOWN,"UNKNOWN"),(cp_model.MODEL_INVALID,"MODEL_INVALID")])
def test_no_values_extracted_from_non_solution_status(monkeypatch,code,name):
    monkeypatch.setattr(cp_model.CpSolver,"solve",lambda self,model:code)
    monkeypatch.setattr(cp_model.CpSolver,"value",lambda *a:pytest.fail("must not extract values"))
    p=solve(scenario())
    assert p.solver.status==name and not p.allocations and not p.validation.valid


def test_feasible_is_not_reported_as_optimal(monkeypatch):
    original=cp_model.CpSolver.solve
    def solve_feasible(self,model):
        code=original(self,model)
        assert code==cp_model.OPTIMAL
        return cp_model.FEASIBLE
    monkeypatch.setattr(cp_model.CpSolver,"solve",solve_feasible)
    p=solve(scenario())
    assert p.solver.status=="FEASIBLE" and p.validation.valid
    assert len(p.solver.stages)==1


def test_later_unknown_preserves_feasible_incumbent_and_unknown_stage(monkeypatch):
    original=cp_model.CpSolver.solve
    calls=[]
    def limited(self,model):
        calls.append(1)
        return original(self,model) if len(calls)==1 else cp_model.UNKNOWN
    monkeypatch.setattr(cp_model.CpSolver,"solve",limited)
    p=solve(scenario())
    assert p.solver.status=="FEASIBLE" and p.validation.valid
    assert p.solver.stages[-1].status=="UNKNOWN"


def test_repeated_single_worker_seed_is_deterministic():
    results=[solve(scenario(minima=(20,10,30))) for _ in range(3)]
    assert results[0].allocations==results[1].allocations==results[2].allocations
    assert results[0].objectives==results[1].objectives==results[2].objectives


def test_priority_baseline_uses_same_capacity_and_timing():
    s=scenario()
    s=with_updates(s,orders=(*s.orders[:2],s.orders[2].model_copy(update={"priority":5})))
    p=baseline(s,"priority")
    assert p.validation.valid
    assert sum(a.quantity for a in p.allocations if a.order_id=="C" and a.arrival_bucket==0)==30


def test_split_prohibition_applies_to_shipments_not_source_lots():
    s=scenario(quantities=(5,),stock=2,replenishment=3)
    s=with_updates(s,hypothetical={"A":Preference(minimum=5,split_allowed=False)})
    p=solve(s)
    assert len({(a.route_id,a.dispatch_bucket) for a in p.allocations})<=1
    assert sum(a.quantity for a in p.allocations)==2  # Primary minimum shortfall favors today.
    s=with_updates(s,supply=tuple(l.model_copy(update={"available_bucket":0}) for l in s.supply))
    p=solve(s)
    assert sum(a.quantity for a in p.allocations)==5
    assert len(p.allocations)==2  # Two lots form one shipment, not a prohibited split.


def test_maximum_delay_zero_prevents_late_recovery():
    s=scenario(stock=0,minima=(40,30,30))
    s=with_updates(s,hypothetical={o.id:Preference(minimum=o.quantity,max_delay=0) for o in s.orders})
    assert not solve(s).allocations


@pytest.mark.parametrize("change",[
    {"quantity":61}, {"arrival_bucket":1}, {"order_id":"missing"},
    {"dispatch_bucket":1,"arrival_bucket":0}, {"quantity":True},
])
def test_independent_validator_rejects_invalid_solver_allocations(change):
    s=scenario()
    row={"order_id":"A","supply_id":"onhand","route_id":"local","dispatch_bucket":0,"arrival_bucket":0,"quantity":20}
    row.update(change)
    assert not validate_allocations(s,[row]).valid


def test_invalid_output_fails_closed_and_supply_is_not_double_counted():
    s=scenario()
    a=Allocation(order_id="A",supply_id="onhand",route_id="local",dispatch_bucket=0,arrival_bucket=0,quantity=40)
    b=a.model_copy(update={"order_id":"B","quantity":30})
    result=make_plan(s,[a,b],SolverOutcome(status="OPTIMAL",version="test",elapsed_seconds=0),"test")
    assert result.solver.status=="MODEL_INVALID" and not result.allocations
    assert not result.validation.valid and result.unfulfilled=={"A":40,"B":30,"C":30}


def test_duplicate_arc_is_rejected():
    s=scenario()
    a=Allocation(order_id="A",supply_id="onhand",route_id="local",dispatch_bucket=0,arrival_bucket=0,quantity=1)
    assert not validate_allocations(s,[a,a]).valid


def test_numerical_overflow_is_rejected_before_model_execution():
    s=scenario(quantities=(100000,),stock=100000,replenishment=100000)
    ancient=s.orders[0].model_copy(update={"original_due_at":datetime(1,1,1,tzinfo=timezone.utc)})
    s=with_updates(s,orders=(ancient,),routes=(s.routes[0].model_copy(update={"capacity":(100000,100000)}),))
    with pytest.raises(ValueError,match="numerical objective bound"):
        solve(s)


def test_small_exhaustive_reference_matches_all_seven_objectives():
    s=scenario(quantities=(2,2),stock=2,replenishment=1,minima=(1,2))
    s=with_updates(s,routes=(s.routes[0].model_copy(update={"unit_cost":2,"shipment_cost":1}),))
    arcs=candidate_arcs(s)
    best=None
    for values in product(*(range(a.upper+1) for a in arcs)):
        allocations=tuple(a.allocation(q) for a,q in zip(arcs,values) if q)
        if not validate_allocations(s,allocations).valid:
            continue
        objectives=objective_breakdown(s,allocations)
        objectives["tie_break"]=sum((i+1)*q for i,q in enumerate(values))
        value=tuple(objectives[k] for k in OBJECTIVES)
        best=value if best is None else min(best,value)
    p=solve(s)
    assert p.solver.status=="OPTIMAL"
    assert tuple(p.objectives[k] for k in OBJECTIVES)==best


def test_seeded_randomized_supply_and_demand_invariants():
    rng=random.Random(20261202)
    for _ in range(30):
        quantities=tuple(rng.randrange(0,8) for _ in range(3))
        minima=tuple(rng.randrange(q+1) for q in quantities)
        s=scenario(quantities=quantities,stock=rng.randrange(15),replenishment=rng.randrange(15),minima=minima)
        p=solve(s)
        assert p.validation.valid and p.solver.status=="OPTIMAL"
        assert validate_allocations(s,p.allocations).valid
        assert sum(p.unfulfilled.values())+sum(a.quantity for a in p.allocations)==sum(quantities)
        for strategy in ("fcfs","priority"):
            assert baseline(s,strategy).validation.valid


def test_baselines_consume_owned_holds_before_competing_for_shared_stock():
    s=scenario(quantities=(2,2),stock=2,replenishment=0)
    shared=s.supply[0].model_copy(update={"id":"a-shared"})
    owned=shared.model_copy(update={"id":"z-reserved","reserved_for":"A"})
    s=with_updates(s,supply=(shared,owned))
    for strategy in ("fcfs","priority"):
        p=baseline(s,strategy)
        assert p.validation.valid and sum(p.unfulfilled.values())==0
        assert any(a.order_id=="A" and a.supply_id=="z-reserved" for a in p.allocations)


def test_baselines_choose_cheaper_equal_arrival_route():
    s=scenario(quantities=(2,),stock=2,replenishment=0)
    expensive=s.routes[0].model_copy(update={"id":"a-expensive","unit_cost":100})
    cheap=s.routes[0].model_copy(update={"id":"z-cheap","unit_cost":1})
    s=with_updates(s,routes=(expensive,cheap))
    assert baseline(s).objectives["cost"]==2


def test_plan_factory_drops_allocations_for_any_non_solution_status():
    s=scenario()
    row=Allocation(order_id="A",supply_id="onhand",route_id="local",dispatch_bucket=0,arrival_bucket=0,quantity=1)
    for status in ("UNKNOWN","INFEASIBLE","MODEL_INVALID"):
        p=make_plan(s,[row],SolverOutcome(status=status,version="injected",elapsed_seconds=0),"test")
        assert not p.allocations and not p.validation.valid
