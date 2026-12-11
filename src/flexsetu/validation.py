"""Independent recomputation of proposal feasibility; never reads solver variables."""
from collections import defaultdict
from bisect import bisect_right
from math import ceil

from pydantic import ValidationError

from flexsetu.planning import Allocation, Scenario, Validation, checked_scenario

OBJECTIVES = (
    "weighted_minimum_shortfall", "original_deadline_shortfall", "unfulfilled",
    "delay", "cost", "split_shipments", "tie_break",
)
FAIRNESS_OBJECTIVE = "worst_customer_minimum_shortfall_bps"


def objective_names(scenario: Scenario) -> tuple[str, ...]:
    """Policy-selected hierarchy; default retains all seven Phase 2 stages."""
    if scenario.config.fairness == "minimax_customer_shortfall":
        return OBJECTIVES[:1] + (FAIRNESS_OBJECTIVE,) + OBJECTIVES[1:]
    return OBJECTIVES


def validate_allocations(scenario: Scenario, allocations) -> Validation:
    """Check all bounds and authorization *catalogues*, not execution consent.

    A shipment group is (order, route, dispatch bucket), allowing multiple supply
    lots on the same vehicle. Holds are eligible only for their owning order.
    """
    try:
        scenario = checked_scenario(scenario)
        rows = tuple(Allocation.model_validate(a.model_dump() if isinstance(a, Allocation) else a)
                     for a in allocations)
    except (ValidationError, TypeError, ValueError):
        return Validation(valid=False, violations=("invalid planning input or allocation contract",))
    orders = {o.id:o for o in scenario.orders}
    lots = {s.id:s for s in scenario.supply}
    routes = {r.id:r for r in scenario.routes}
    demand = defaultdict(int)
    supplied = defaultdict(int)
    capacity = defaultdict(int)
    original = defaultdict(int)
    groups = defaultdict(set)
    violations = []
    seen = set()
    for a in rows:
        key=(a.order_id,a.supply_id,a.route_id,a.dispatch_bucket)
        if key in seen:
            violations.append("duplicate allocation arc")
        seen.add(key)
        if a.order_id not in orders or a.supply_id not in lots or a.route_id not in routes:
            violations.append("unknown allocation reference")
            continue
        o,s,r=orders[a.order_id],lots[a.supply_id],routes[a.route_id]
        p=scenario.preference(o)
        if a.dispatch_bucket >= len(scenario.buckets) or a.arrival_bucket >= len(scenario.buckets):
            violations.append("allocation outside horizon")
            continue
        if s.status not in {"ON_HAND","CONFIRMED"}:
            violations.append("ineligible supply status")
        if s.reserved_for not in {None,o.id}:
            violations.append("reservation belongs to another order")
        if s.sku not in {o.sku,*p.substitute_skus}:
            violations.append("unsupported SKU substitution")
        if s.warehouse not in {o.warehouse,*p.alternative_warehouses}:
            violations.append("unsupported warehouse alternative")
        if (r.origin,r.destination)!=(s.warehouse,o.warehouse):
            violations.append("invalid route")
        if a.dispatch_bucket<s.available_bucket:
            violations.append("dispatch precedes supply")
        if a.arrival_bucket!=a.dispatch_bucket+r.lead_buckets:
            violations.append("arrival does not match route lead time")
        due_index=bisect_right(scenario.buckets,o.original_due_at)-1
        if a.arrival_bucket>due_index+p.max_delay:
            violations.append("arrival exceeds modeled maximum delay")
        demand[o.id]+=a.quantity
        supplied[s.id]+=a.quantity
        capacity[r.id,a.dispatch_bucket]+=a.quantity
        groups[o.id].add((r.id,a.dispatch_bucket))
        if scenario.buckets[a.arrival_bucket]<=o.original_due_at:
            original[o.id]+=a.quantity
    for o in scenario.orders:
        if demand[o.id]>o.remaining:
            violations.append("allocation exceeds remaining demand")
        if original[o.id]<o.mandatory_original_units:
            violations.append("mandatory original commitment unmet")
        if not scenario.preference(o).split_allowed and len(groups[o.id])>1:
            violations.append("modeled split prohibition violated")
    if any(supplied[s.id]>s.quantity for s in scenario.supply):
        violations.append("allocation exceeds supply lot")
    if any(q>routes[rid].capacity[b] for (rid,b),q in capacity.items()):
        violations.append("route departure capacity exceeded")
    return Validation(valid=not violations,violations=tuple(sorted(set(violations))))


def objective_breakdown(scenario: Scenario, allocations) -> dict[str,int]:
    """Recompute objective values on validated plans with original deadlines fixed.

    tie_break is recomputed by the optimizer with its full eligible-arc index;
    this function's other six terms are independent of model construction.
    """
    orders={o.id:o for o in scenario.orders}
    routes={r.id:r for r in scenario.routes}
    by_order=defaultdict(list)
    groups=set()
    delay=cost=0
    for a in allocations:
        by_order[a.order_id].append(a)
        o=orders[a.order_id]
        r=routes[a.route_id]
        groups.add((o.id,r.id,a.dispatch_bucket))
        delay+=a.quantity*ceil(max(0,(scenario.buckets[a.arrival_bucket]-o.original_due_at).total_seconds()))
        cost+=a.quantity*r.unit_cost
    cost+=sum(routes[rid].shipment_cost for _,rid,_ in groups)
    weighted=original=unfulfilled=split=0
    customer_minima=defaultdict(int)
    customer_shortfalls=defaultdict(int)
    for o in scenario.orders:
        rows=by_order[o.id]
        p=scenario.preference(o)
        immediate=sum(a.quantity for a in rows if a.arrival_bucket<=p.min_bucket)
        on_time=sum(a.quantity for a in rows if scenario.buckets[a.arrival_bucket]<=o.original_due_at)
        shortfall=max(0,p.minimum-immediate)
        weighted+=o.priority*shortfall
        customer_minima[o.customer_id]+=p.minimum
        customer_shortfalls[o.customer_id]+=shortfall
        original+=o.remaining-on_time
        unfulfilled+=o.remaining-sum(a.quantity for a in rows)
        split+=max(0,len({(a.route_id,a.dispatch_bucket) for a in rows})-1)
    values=dict(zip(OBJECTIVES,(weighted,original,unfulfilled,delay,cost,split,0)))
    if scenario.config.fairness == "minimax_customer_shortfall":
        # Integer ceiling avoids float rounding. An order's shortfall is first
        # computed at its own minimum deadline; surplus on a different order
        # cannot erase it. Aggregate per customer, not per order count.
        values[FAIRNESS_OBJECTIVE]=max((
            (10_000*customer_shortfalls[customer]+minimum-1)//minimum
            for customer,minimum in customer_minima.items() if minimum
        ),default=0)
    return {name:values[name] for name in objective_names(scenario)}
