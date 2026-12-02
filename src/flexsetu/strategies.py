"""Greedy baselines share the optimizer's physical constraints and partial policy."""
from collections import defaultdict
from time import perf_counter

from flexsetu.optimizer import candidate_arcs, make_plan
from flexsetu.planning import Scenario, SolverOutcome, checked_scenario
from flexsetu.validation import validate_allocations


def baseline(scenario: Scenario | dict, strategy: str="fcfs"):
    if strategy not in {"fcfs","priority"}:
        raise ValueError("unsupported allocation baseline")
    scenario=checked_scenario(scenario)
    started=perf_counter()
    order_key=(lambda o:(o.created_at,o.id)) if strategy=="fcfs" else (
        lambda o:(-o.priority,o.original_due_at,o.created_at,o.id))
    order_sequence=sorted(scenario.orders,key=order_key)
    arcs=candidate_arcs(scenario)
    remaining={o.id:o.remaining for o in scenario.orders}
    supply={s.id:s.quantity for s in scenario.supply}
    lots={s.id:s for s in scenario.supply}
    routes={r.id:r for r in scenario.routes}
    capacity={(r.id,b):q for r in scenario.routes for b,q in enumerate(r.capacity)}
    used=defaultdict(set)
    rows=[]
    # Departures are chronological; order priority determines competition at a
    # shared departure. No synthetic evaluation preference is passed implicitly.
    for b in range(len(scenario.buckets)):
        for o in order_sequence:
            eligible=sorted((a for a in arcs if a.order_id==o.id and a.dispatch_bucket==b),
                            key=lambda a:(a.arrival_bucket,lots[a.supply_id].reserved_for is None,
                                          routes[a.route_id].unit_cost,routes[a.route_id].shipment_cost,
                                          a.route_id,a.supply_id))
            for a in eligible:
                group=(a.route_id,b)
                if not scenario.preference(o).split_allowed and used[o.id] and group not in used[o.id]:
                    continue
                q=min(remaining[o.id],supply[a.supply_id],capacity[a.route_id,b])
                if q:
                    rows.append(a.allocation(q))
                    remaining[o.id]-=q
                    supply[a.supply_id]-=q
                    capacity[a.route_id,b]-=q
                    used[o.id].add(group)
    valid=validate_allocations(scenario,rows)
    # A greedy failure of a mandatory constraint is not a proof of global
    # infeasibility. Return UNKNOWN and no candidate; the optimizer can diagnose.
    status="FEASIBLE" if valid.valid else "UNKNOWN"
    if not valid.valid:
        rows=[]
    return make_plan(scenario,rows,SolverOutcome(status=status,version="deterministic-greedy-v1",
                     elapsed_seconds=perf_counter()-started),strategy,
                     reasons=("Chronological departures with "+strategy+" order ranking; partial allocations are proposals only.",))
