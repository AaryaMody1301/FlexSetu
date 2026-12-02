"""Seeded SimPy execution of a static proposal against later synthetic events.

There is no database dependency and no execution authorization. Random outcomes
are realized only after the plan exists, keyed by lot identity for paired trials.
"""
from collections import defaultdict
from hashlib import sha256
import json
import random
from time import perf_counter
from typing import Annotated, Literal, Mapping, Self

from pydantic import Field, model_validator
import simpy

from flexsetu.planning import (
    Allocation, Bucket, Contract, Preference, RecoveryPlan, Scenario,
    checked_scenario,
)
from flexsetu.schemas import Identifier

Bps = Annotated[int, Field(strict=True, ge=0, le=10_000)]


class SupplyOverride(Contract):
    supply_id: Identifier
    delay_buckets: Bucket = 0
    cancelled: bool = Field(default=False, strict=True)


class RequirementChange(Contract):
    order_id: Identifier
    at_bucket: Bucket
    preference: Preference


class RefusalEvent(Contract):
    customer_id: Identifier
    at_bucket: Bucket


class SimulationConfig(Contract):
    seed: Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)] = 0
    cancel_probability_bps: Bps = 0
    delay_probability_bps: Bps = 0
    max_delay_buckets: Bucket = 1
    uncertain_arrival_probability_bps: Bps = 5000
    supply_overrides: tuple[SupplyOverride, ...] = Field(default=(), max_length=80)
    requirement_changes: tuple[RequirementChange, ...] = Field(default=(), max_length=30)
    refusals: tuple[RefusalEvent, ...] = Field(default=(), max_length=30)

    @model_validator(mode="after")
    def unique_events(self) -> Self:
        if len({x.supply_id for x in self.supply_overrides}) != len(self.supply_overrides):
            raise ValueError("duplicate supply override")
        changes = [(x.order_id,x.at_bucket) for x in self.requirement_changes]
        if len(set(changes)) != len(changes):
            raise ValueError("duplicate modeled requirement change")
        if len({x.customer_id for x in self.refusals}) != len(self.refusals):
            raise ValueError("duplicate modeled refusal")
        return self


class TimelineEvent(Contract):
    bucket: int
    kind: str
    reference: str
    quantity: int = 0


class SupplyRealization(Contract):
    supply_id: Identifier
    available_bucket: int | None
    quantity: int
    cancelled: bool


class SimulationMetrics(Contract):
    ordered_units: int
    original_on_time_units: int
    original_on_time_unit_fill: float | None
    hypothetical_revised_on_time_units: int
    hypothetical_revised_on_time_unit_fill: float | None
    customer_minima_satisfied: int
    customer_count: int
    weighted_unmet_minimum: int
    remaining_unfulfilled_demand: int
    average_delivery_delay_minutes: float
    recovery_cost: int
    split_shipments: int
    historical_on_time_unknown_units: int = 0


class SimulationResult(Contract):
    scenario_hash: str
    seed: int
    realizations_hash: str
    realizations: tuple[SupplyRealization, ...]
    deliveries: tuple[Allocation, ...]
    timeline: tuple[TimelineEvent, ...]
    metrics: SimulationMetrics
    remaining_inventory: dict[str,int]
    in_transit_units: int
    constraint_violations: tuple[str, ...]
    valid: bool
    outcome: Literal["RECOVERED", "ESCALATED"]
    simulation_seconds: float
    solver_seconds: float
    authorized_for_execution: Literal[False] = False


def evaluate_metrics(
    scenario: Scenario, allocations: tuple[Allocation, ...] | list[Allocation],
    truth: Mapping[str,Preference] | None = None,
) -> SimulationMetrics:
    """Evaluate completed deliveries; truth never participates in plan creation.

    Revised fill counts each modeled minimum by its minimum deadline, and the
    remaining units by its maximum-delay deadline. It is a hypothetical metric.
    Previously delivered units have no delivery timestamps in the planning
    contract, so fill ratios are unknown if that historical quantity is nonzero.
    """
    scenario=checked_scenario(scenario)
    truth=dict(truth) if truth is not None else {}
    orders={o.id:o for o in scenario.orders}
    routes={r.id:r for r in scenario.routes}
    if set(truth)-orders.keys():
        raise ValueError("unknown evaluation preference order")
    on_time=0
    revised_on_time=0
    unmet=0
    met_by_customer=defaultdict(lambda:True)
    unfulfilled=0
    delivered_total=0
    delay_minutes=0.0
    groups=set()
    cost=0
    for a in allocations:
        if a.order_id not in orders or a.route_id not in routes or a.arrival_bucket>=len(scenario.buckets):
            raise ValueError("invalid completed-delivery reference")
        o=orders[a.order_id]
        if scenario.buckets[a.arrival_bucket]<=o.original_due_at:
            on_time+=a.quantity
        delay_minutes+=a.quantity*max(0,(scenario.buckets[a.arrival_bucket]-o.original_due_at).total_seconds()/60)
        delivered_total+=a.quantity
        cost+=a.quantity*routes[a.route_id].unit_cost
        groups.add((a.order_id,a.route_id,a.dispatch_bucket))
    for order_id,route_id,bucket in groups:
        cost+=routes[route_id].shipment_cost
    for o in scenario.orders:
        p=truth.get(o.id) or scenario.preference(o)
        if p.minimum>o.remaining or p.min_bucket>=len(scenario.buckets):
            raise ValueError("invalid evaluation preference")
        deliveries=[a for a in allocations if a.order_id==o.id]
        total=sum(a.quantity for a in deliveries)
        if total>o.remaining:
            raise ValueError("completed delivery exceeds demand")
        immediate=sum(a.quantity for a in deliveries if a.arrival_bucket<=p.min_bucket)
        minimum_shortfall=max(0,p.minimum-immediate)
        unmet+=o.priority*minimum_shortfall
        met_by_customer[o.customer_id] &= minimum_shortfall==0
        unfulfilled+=o.remaining-total
        # max_delay uses bucket index of the last bucket at/before original due.
        due_index=max((i for i,t in enumerate(scenario.buckets) if t<=o.original_due_at),default=-1)
        latest=min(len(scenario.buckets)-1,due_index+p.max_delay)
        revised_total=sum(a.quantity for a in deliveries if a.arrival_bucket<=latest)
        revised_on_time+=min(immediate,p.minimum)+min(max(0,revised_total-min(immediate,p.minimum)),o.remaining-p.minimum)
    splits=sum(max(0,sum(1 for group in groups if group[0]==o.id)-1) for o in scenario.orders)
    ordered=sum(o.quantity for o in scenario.orders)
    historical=sum(o.delivered for o in scenario.orders)
    return SimulationMetrics(
        ordered_units=ordered,original_on_time_units=on_time,
        original_on_time_unit_fill=(on_time/ordered if ordered else 1.0) if historical==0 else None,
        hypothetical_revised_on_time_units=revised_on_time,
        hypothetical_revised_on_time_unit_fill=(revised_on_time/ordered if ordered else 1.0) if historical==0 else None,
        customer_minima_satisfied=sum(met_by_customer.values()),customer_count=len(met_by_customer),
        weighted_unmet_minimum=unmet,remaining_unfulfilled_demand=unfulfilled,
        average_delivery_delay_minutes=delay_minutes/delivered_total if delivered_total else 0.0,
        recovery_cost=cost,split_shipments=splits,historical_on_time_unknown_units=historical,
    )


def _realize(scenario: Scenario, config: SimulationConfig) -> tuple[SupplyRealization, ...]:
    overrides={x.supply_id:x for x in config.supply_overrides}
    if set(overrides)-{x.id for x in scenario.supply}:
        raise ValueError("unknown simulation supply override")
    result=[]
    for lot in sorted(scenario.supply,key=lambda x:x.id):
        # Stable identity-derived streams prevent strategy-specific draw counts.
        seed=int.from_bytes(sha256(f"{config.seed}:{lot.id}".encode()).digest()[:8],"big")
        rng=random.Random(seed)
        cancelled=lot.status in {"CANCELLED","RECEIVED"}
        delay=0
        if lot.status in {"CONFIRMED","UNCERTAIN"}:
            cancelled |= rng.randrange(10000)<config.cancel_probability_bps
            if lot.status=="UNCERTAIN":
                cancelled |= rng.randrange(10000)>=config.uncertain_arrival_probability_bps
            if rng.randrange(10000)<config.delay_probability_bps and config.max_delay_buckets:
                delay=rng.randint(1,config.max_delay_buckets)
        if lot.id in overrides:
            if lot.status not in {"CONFIRMED","UNCERTAIN"}:
                raise ValueError("only future supply can be overridden")
            override=overrides[lot.id]
            cancelled=override.cancelled
            delay=override.delay_buckets
        result.append(SupplyRealization(supply_id=lot.id,
            available_bucket=None if cancelled else lot.available_bucket+delay,
            quantity=lot.quantity,cancelled=cancelled))
    return tuple(result)


def simulate(plan: RecoveryPlan, config: SimulationConfig | None = None) -> SimulationResult:
    """Run events through and including the final bucket; never mutate a record."""
    from flexsetu.validation import validate_allocations

    started=perf_counter()
    plan=RecoveryPlan.model_validate(plan.model_dump())
    scenario=checked_scenario(plan.scenario)
    config=SimulationConfig.model_validate((config or SimulationConfig()).model_dump())
    if plan.input_hash!=scenario.fingerprint or not plan.validation.valid:
        raise ValueError("invalid or stale planning proposal")
    if plan.solver.status not in {"OPTIMAL","FEASIBLE"}:
        raise ValueError("simulation requires a solution")
    validation=validate_allocations(scenario,plan.allocations)
    if not validation.valid:
        raise ValueError("simulation refuses invalid allocation")
    horizon=len(scenario.buckets)-1
    orders={o.id:o for o in scenario.orders}
    customers={o.customer_id for o in scenario.orders}
    for change in config.requirement_changes:
        if change.order_id not in orders or change.at_bucket>horizon or change.preference.min_bucket<change.at_bucket:
            raise ValueError("invalid modeled requirement change")
        hypothetical={**scenario.hypothetical,change.order_id:change.preference}
        checked_scenario(scenario.model_copy(update={"hypothetical":hypothetical}))
    if any(x.customer_id not in customers or x.at_bucket>horizon for x in config.refusals):
        raise ValueError("invalid modeled refusal")
    realized=_realize(scenario,config)
    realization_hash=sha256(json.dumps([x.model_dump() for x in realized],sort_keys=True).encode()).hexdigest()
    env=simpy.Environment()
    available={lot.id:0 for lot in scenario.supply}
    receipts=defaultdict(int)
    departed=defaultdict(int)
    delivered_lot=defaultdict(int)
    transit={}
    transit_lot=defaultdict(int)
    route_used=defaultdict(int)
    demand_used=defaultdict(int)
    refused=set()
    requirements={}
    completed=[]
    timeline=[]
    violations=[]

    def emit(kind,reference,quantity=0):
        timeline.append(TimelineEvent(bucket=int(env.now),kind=kind,reference=reference,quantity=quantity))

    def conserve():
        for lot in scenario.supply:
            if receipts[lot.id]!=available[lot.id]+departed[lot.id] or available[lot.id]<0:
                violations.append("inventory conservation")
            if departed[lot.id]!=delivered_lot[lot.id]+transit_lot[lot.id]:
                violations.append("transport conservation")
        if any(demand_used[o.id]>o.remaining for o in scenario.orders):
            violations.append("demand conservation")
        if violations:
            raise ValueError("simulation conservation failure")

    def supply_arrives(item):
        available[item.supply_id]+=item.quantity
        receipts[item.supply_id]+=item.quantity
        emit("INVENTORY_AVAILABLE",item.supply_id,item.quantity)

    def dispatch(index):
        a=plan.allocations[index]
        route=next(r for r in scenario.routes if r.id==a.route_id)
        key=(a.route_id,a.dispatch_bucket)
        if orders[a.order_id].customer_id in refused:
            emit("DISPATCH_REFUSED",a.order_id,a.quantity)
            return
        if available[a.supply_id]<a.quantity:
            emit("DISPATCH_SUPPLY_UNAVAILABLE",a.supply_id,a.quantity)
            return
        if route_used[key]+a.quantity>route.capacity[a.dispatch_bucket]:
            emit("DISPATCH_CAPACITY_UNAVAILABLE",a.route_id,a.quantity)
            return
        available[a.supply_id]-=a.quantity
        departed[a.supply_id]+=a.quantity
        transit[index]=a.quantity
        transit_lot[a.supply_id]+=a.quantity
        route_used[key]+=a.quantity
        emit("TRANSPORT_DEPARTURE",a.order_id,a.quantity)

    def arrive(index):
        a=plan.allocations[index]
        quantity=transit.pop(index,0)
        if quantity:
            transit_lot[a.supply_id]-=quantity
            completed.append(a)
            delivered_lot[a.supply_id]+=quantity
            demand_used[a.order_id]+=quantity
            emit("DELIVERY_COMPLETED",a.order_id,quantity)

    def requirement(change):
        requirements[change.order_id]=change.preference
        emit("MODELED_REQUIREMENT_CHANGED",change.order_id)

    def refusal(item):
        refused.add(item.customer_id)
        emit("SIMULATED_NEGOTIATION_REFUSAL",item.customer_id)

    # Stable creation order becomes SimPy FIFO order at equal timestamps.
    # Supply -> requirement/refusal -> dispatch -> arrival -> horizon checkpoint.
    events=[]
    for item in realized:
        if item.cancelled:
            original=next(x for x in scenario.supply if x.id==item.supply_id)
            kind="ALREADY_RECEIVED_SUPPLY_EXCLUDED" if original.status=="RECEIVED" else "REPLENISHMENT_CANCELLED"
            events.append((0,0,item.supply_id,lambda item=item,kind=kind:emit(kind,item.supply_id,item.quantity)))
        elif item.available_bucket<=horizon:
            events.append((item.available_bucket,0,item.supply_id,lambda item=item:supply_arrives(item)))
            original=next(x for x in scenario.supply if x.id==item.supply_id)
            if item.available_bucket>original.available_bucket:
                events.append((original.available_bucket,0,item.supply_id+"-delay",lambda item=item:emit("SUPPLIER_DELAY",item.supply_id,item.quantity)))
        else:
            events.append((0,0,item.supply_id,lambda item=item:emit("SUPPLY_BEYOND_HORIZON",item.supply_id,item.quantity)))
    for change in config.requirement_changes:
        events.append((change.at_bucket,1,change.order_id,lambda change=change:requirement(change)))
    for item in config.refusals:
        events.append((item.at_bucket,1,item.customer_id,lambda item=item:refusal(item)))
    for i,a in enumerate(plan.allocations):
        events.append((a.dispatch_bucket,2,f"{i:06}",lambda i=i:dispatch(i)))
        events.append((a.arrival_bucket,3,f"{i:06}",lambda i=i:arrive(i)))
    events.append((horizon,4,"horizon",lambda:emit("PLANNING_HORIZON_REACHED","horizon")))

    def event_process(at,callback):
        yield env.timeout(at)
        callback()
        conserve()

    for at,priority,key,callback in sorted(events,key=lambda e:e[:3]):
        env.process(event_process(at,callback))
    # env.run(until=horizon) excludes normal events exactly at horizon.
    while env.peek()<=horizon:
        env.step()
    metrics=evaluate_metrics(scenario,completed,requirements)
    for o in scenario.orders:
        remaining=o.remaining-demand_used[o.id]
        if remaining:
            emit("UNFULFILLED_AT_HORIZON",o.id,remaining)
    return SimulationResult(
        scenario_hash=scenario.fingerprint,seed=config.seed,realizations_hash=realization_hash,
        realizations=realized,deliveries=tuple(completed),timeline=tuple(timeline),metrics=metrics,
        remaining_inventory=available,in_transit_units=sum(transit.values()),
        constraint_violations=tuple(violations),valid=not violations,
        outcome="RECOVERED" if metrics.remaining_unfulfilled_demand==0 and metrics.weighted_unmet_minimum==0 else "ESCALATED",
        simulation_seconds=perf_counter()-started,solver_seconds=plan.solver.elapsed_seconds,
    )
