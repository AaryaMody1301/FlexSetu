"""Discrete-event boundary, conservation and information-timing regressions."""
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError
import pytest

from flexsetu.planning import (
    Allocation, PlanningOrder, Preference, RecoveryPlan, Route, Scenario,
    SolverOutcome, SupplyLot, Validation,
)
from flexsetu.simulation import (
    RefusalEvent, RequirementChange, SimulationConfig, SupplyOverride,
    evaluate_metrics, simulate,
)


def scenario(*,supply_at=0,lead=0,quantity=4,capacity=4,buckets=3,status="CONFIRMED"):
    start=datetime(2026,12,1,8,tzinfo=timezone.utc)
    times=tuple(start+timedelta(days=i) for i in range(buckets))
    return Scenario(id="sim-test",snapshot_id="test-version-1",buckets=times,
        orders=(PlanningOrder(id="A",customer_id="CUSTOMER-A",sku="SKU",warehouse="WH",
            quantity=quantity,original_due_at=times[supply_at+lead],created_at=start,
            recorded=Preference(minimum=quantity,min_bucket=supply_at+lead)),),
        supply=(SupplyLot(id="SUPPLY",sku="SKU",warehouse="WH",quantity=quantity,
            available_bucket=supply_at,status=status),),
        routes=(Route(id="ROUTE",origin="WH",destination="WH",lead_buckets=lead,
            capacity=(capacity,)*buckets,unit_cost=2,shipment_cost=3),))


def plan(s,*,dispatch=None,quantity=None):
    lot=s.supply[0]
    dispatch=lot.available_bucket if dispatch is None else dispatch
    a=Allocation(order_id="A",supply_id=lot.id,route_id="ROUTE",dispatch_bucket=dispatch,
        arrival_bucket=dispatch+s.routes[0].lead_buckets,
        quantity=lot.quantity if quantity is None else quantity)
    return RecoveryPlan(scenario=s,input_hash=s.fingerprint,strategy="fixture-execution",
        allocations=(a,),unfulfilled={"A":s.orders[0].remaining-a.quantity},
        solver=SolverOutcome(status="OPTIMAL",version="test-fixture",elapsed_seconds=0),
        validation=Validation(valid=True))


def test_inventory_precedes_departure_precedes_zero_lead_delivery():
    result=simulate(plan(scenario()))
    kinds=[x.kind for x in result.timeline if x.bucket==0]
    assert kinds==["INVENTORY_AVAILABLE","TRANSPORT_DEPARTURE","DELIVERY_COMPLETED"]
    assert result.metrics.original_on_time_unit_fill==1
    assert result.remaining_inventory=={"SUPPLY":0}
    assert result.in_transit_units==0
    assert result.valid and result.constraint_violations==()


def test_dispatch_is_not_delivery_before_lead_time():
    result=simulate(plan(scenario(lead=1)))
    departure=next(x for x in result.timeline if x.kind=="TRANSPORT_DEPARTURE")
    arrival=next(x for x in result.timeline if x.kind=="DELIVERY_COMPLETED")
    assert departure.bucket==0 and arrival.bucket==1
    assert result.metrics.original_on_time_units==4


def test_exact_horizon_and_deadline_delivery_is_included():
    s=scenario(supply_at=1,lead=1)
    result=simulate(plan(s))
    assert result.deliveries[0].arrival_bucket==2
    assert result.metrics.original_on_time_unit_fill==1
    assert result.metrics.remaining_unfulfilled_demand==0
    assert result.outcome=="RECOVERED"
    assert result.timeline[-1].kind=="PLANNING_HORIZON_REACHED"


def test_one_bucket_horizon_still_processes_zero_time_events():
    result=simulate(plan(scenario(buckets=1)))
    assert result.metrics.original_on_time_units==4
    assert result.outcome=="RECOVERED"


def test_cancelled_future_replenishment_causes_visible_escalation():
    s=scenario(supply_at=1)
    result=simulate(plan(s),SimulationConfig(cancel_probability_bps=10000))
    assert result.deliveries==()
    assert result.metrics.remaining_unfulfilled_demand==4
    assert result.metrics.weighted_unmet_minimum==4
    assert result.outcome=="ESCALATED" and result.valid
    assert {e.kind for e in result.timeline}>={"REPLENISHMENT_CANCELLED","DISPATCH_SUPPLY_UNAVAILABLE","UNFULFILLED_AT_HORIZON"}


def test_delayed_supply_cannot_back_earlier_dispatch():
    result=simulate(plan(scenario(supply_at=1)),SimulationConfig(
        supply_overrides=(SupplyOverride(supply_id="SUPPLY",delay_buckets=1),)))
    assert result.deliveries==()
    assert result.remaining_inventory["SUPPLY"]==4
    assert result.metrics.original_on_time_units==0
    assert "SUPPLIER_DELAY" in {e.kind for e in result.timeline}


def test_delayed_supply_beyond_horizon_is_not_inventory():
    result=simulate(plan(scenario(supply_at=1)),SimulationConfig(
        supply_overrides=(SupplyOverride(supply_id="SUPPLY",delay_buckets=2),)))
    assert result.remaining_inventory["SUPPLY"]==0
    assert result.metrics.remaining_unfulfilled_demand==4


def test_seeded_results_reproduce_except_measured_latency():
    p=plan(scenario(supply_at=1))
    config=SimulationConfig(seed=913,cancel_probability_bps=2000,delay_probability_bps=5000)
    first,second=(simulate(p,config) for _ in range(2))
    assert first.model_dump(exclude={"simulation_seconds"})==second.model_dump(exclude={"simulation_seconds"})


def test_paired_realizations_do_not_depend_on_strategy_allocation():
    s=scenario(supply_at=1)
    config=SimulationConfig(seed=23,cancel_probability_bps=5000,delay_probability_bps=5000)
    first=simulate(plan(s),config)
    second=simulate(plan(s,quantity=2),config)
    assert first.realizations_hash==second.realizations_hash
    assert first.realizations==second.realizations


def test_refusal_before_same_bucket_departure_keeps_original_backlog():
    p=plan(scenario())
    before=p.model_dump_json()
    result=simulate(p,SimulationConfig(refusals=(RefusalEvent(customer_id="CUSTOMER-A",at_bucket=0),)))
    assert result.deliveries==()
    assert result.remaining_inventory["SUPPLY"]==4
    assert result.metrics.remaining_unfulfilled_demand==4
    assert p.model_dump_json()==before


def test_refusal_after_departure_does_not_destroy_in_transit_stock():
    result=simulate(plan(scenario(lead=1)),SimulationConfig(
        refusals=(RefusalEvent(customer_id="CUSTOMER-A",at_bucket=1),)))
    assert sum(a.quantity for a in result.deliveries)==4
    assert result.in_transit_units==0


def test_requirement_change_is_isolated_and_preserves_original_deadline():
    p=plan(scenario(supply_at=1),quantity=2)
    before=p.scenario.fingerprint
    result=simulate(p,SimulationConfig(requirement_changes=(RequirementChange(
        order_id="A",at_bucket=1,preference=Preference(minimum=2,min_bucket=1)),)))
    assert result.metrics.customer_minima_satisfied==1
    assert result.metrics.weighted_unmet_minimum==0
    assert result.metrics.remaining_unfulfilled_demand==2
    assert p.scenario.fingerprint==before


def test_retroactive_requirement_change_is_rejected():
    with pytest.raises(ValueError,match="requirement change"):
        simulate(plan(scenario()),SimulationConfig(requirement_changes=(RequirementChange(
            order_id="A",at_bucket=1,preference=Preference(minimum=2,min_bucket=0)),)))


@pytest.mark.parametrize("config",[
    {"supply_overrides":[{"supply_id":"MISSING"}]},
    {"refusals":[{"customer_id":"MISSING","at_bucket":0}]},
    {"requirement_changes":[{"order_id":"MISSING","at_bucket":0,"preference":{"minimum":1}}]},
])
def test_invalid_event_references_fail_closed(config):
    with pytest.raises(ValueError):
        simulate(plan(scenario()),SimulationConfig.model_validate(config))


@pytest.mark.parametrize("kwargs",[
    {"seed":True},{"seed":-1},{"cancel_probability_bps":10001},
    {"delay_probability_bps":-1},{"max_delay_buckets":24},
    {"supply_overrides":[{"supply_id":"SUPPLY"},{"supply_id":"SUPPLY"}]},
])
def test_simulation_workloads_are_strictly_bounded(kwargs):
    with pytest.raises(ValidationError):
        SimulationConfig(**kwargs)


def test_invalid_allocation_is_revalidated_instead_of_trusting_plan_flag():
    with pytest.raises(ValueError,match="invalid allocation"):
        simulate(plan(scenario(capacity=2)))


def test_snapshot_hash_mismatch_rejects_stale_plan():
    p=plan(scenario()).model_copy(update={"input_hash":"incorrect"})
    with pytest.raises(ValueError,match="stale"):
        simulate(p)


def test_unknown_solver_status_is_not_simulated_as_infeasibility():
    p=plan(scenario())
    p=p.model_copy(update={"solver":p.solver.model_copy(update={"status":"UNKNOWN"})})
    with pytest.raises(ValueError,match="requires a solution"):
        simulate(p)


def test_uniform_truth_evaluation_does_not_rewrite_planning_inputs():
    s=scenario()
    p=plan(s,quantity=2)
    before=s.fingerprint
    original=evaluate_metrics(s,p.allocations)
    flexible=evaluate_metrics(s,p.allocations,{"A":Preference(minimum=2)})
    assert original.weighted_unmet_minimum==2
    assert flexible.weighted_unmet_minimum==0
    assert original.original_on_time_unit_fill==flexible.original_on_time_unit_fill==0.5
    assert s.fingerprint==before


def test_shipment_cost_is_charged_once_for_lot_fragments():
    s=scenario()
    a=plan(s,quantity=2).allocations[0]
    metrics=evaluate_metrics(s,[a,a])
    assert metrics.recovery_cost==4*2+3
    assert metrics.split_shipments==0


def test_unknown_historical_delivery_times_are_not_invented():
    s=scenario()
    o=s.orders[0].model_copy(update={"delivered":1,"recorded":Preference(minimum=3)})
    s=s.model_copy(update={"orders":(o,)})
    metrics=evaluate_metrics(s,[])
    assert metrics.original_on_time_unit_fill is None
    assert metrics.historical_on_time_unknown_units==1


def test_uncertain_receipt_does_not_turn_into_an_unplanned_delivery():
    s=scenario(status="UNCERTAIN",supply_at=1)
    p=plan(s).model_copy(update={"allocations":(),"unfulfilled":{"A":4}})
    result=simulate(p,SimulationConfig(uncertain_arrival_probability_bps=10000))
    assert result.remaining_inventory["SUPPLY"]==4
    assert result.deliveries==()
    assert result.metrics.remaining_unfulfilled_demand==4


def test_zero_inventory_and_empty_plan_escalates_without_negative_balances():
    s=scenario()
    s=s.model_copy(update={"supply":()})
    p=plan(scenario()).model_copy(update={"scenario":s,"input_hash":s.fingerprint,
        "allocations":(),"unfulfilled":{"A":4}})
    result=simulate(p)
    assert result.remaining_inventory=={}
    assert result.metrics.weighted_unmet_minimum==4
    assert result.valid and result.outcome=="ESCALATED"


def test_seeded_disruptions_preserve_stock_and_demand_invariants():
    p=plan(scenario(supply_at=1))
    for seed in range(25):
        result=simulate(p,SimulationConfig(seed=seed,cancel_probability_bps=2500,
            delay_probability_bps=5000,max_delay_buckets=2))
        delivered=sum(a.quantity for a in result.deliveries)
        received=sum(e.quantity for e in result.timeline if e.kind=="INVENTORY_AVAILABLE")
        assert received==sum(result.remaining_inventory.values())+delivered+result.in_transit_units
        assert delivered+result.metrics.remaining_unfulfilled_demand==4
        assert 0<=delivered<=4
        assert result.constraint_violations==()
