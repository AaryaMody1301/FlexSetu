"""Integer CP-SAT allocation with bounded sequential lexicographic objectives."""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from math import ceil
from time import perf_counter

import ortools
from ortools.sat.python import cp_model

from flexsetu.planning import (
    Allocation, RecoveryPlan, Scenario, SolverOutcome, SolverStage, Validation,
    checked_scenario,
)
from flexsetu.validation import objective_breakdown, objective_names, validate_allocations


@dataclass(frozen=True, order=True)
class Arc:
    order_id: str
    supply_id: str
    route_id: str
    dispatch_bucket: int
    arrival_bucket: int
    upper: int

    def allocation(self, quantity: int) -> Allocation:
        return Allocation(order_id=self.order_id,supply_id=self.supply_id,
                          route_id=self.route_id,dispatch_bucket=self.dispatch_bucket,
                          arrival_bucket=self.arrival_bucket,quantity=quantity)


def candidate_arcs(scenario: Scenario) -> tuple[Arc,...]:
    """Eligible lot/order/departure paths. Explicit routes are required locally too."""
    arcs=[]
    for o in sorted(scenario.orders,key=lambda x:x.id):
        p=scenario.preference(o)
        latest=bisect_right(scenario.buckets,o.original_due_at)-1+p.max_delay
        for s in sorted(scenario.supply,key=lambda x:x.id):
            if (s.status not in {"ON_HAND","CONFIRMED"} or s.reserved_for not in {None,o.id}
                or s.sku not in {o.sku,*p.substitute_skus}
                or s.warehouse not in {o.warehouse,*p.alternative_warehouses}):
                continue
            for r in sorted(scenario.routes,key=lambda x:x.id):
                if (r.origin,r.destination)!=(s.warehouse,o.warehouse):
                    continue
                for b in range(s.available_bucket,len(scenario.buckets)-r.lead_buckets):
                    arrival=b+r.lead_buckets
                    upper=min(o.remaining,s.quantity,r.capacity[b])
                    if upper and arrival<=latest:
                        arcs.append(Arc(o.id,s.id,r.id,b,arrival,upper))
    return tuple(sorted(arcs))


def _status(code) -> str:
    return {cp_model.OPTIMAL:"OPTIMAL",cp_model.FEASIBLE:"FEASIBLE",
            cp_model.INFEASIBLE:"INFEASIBLE",cp_model.UNKNOWN:"UNKNOWN",
            cp_model.MODEL_INVALID:"MODEL_INVALID"}.get(code,"MODEL_INVALID")


def make_plan(scenario: Scenario, allocations, solver: SolverOutcome, strategy: str,
              *, reasons=(), invalid: Validation | None=None) -> RecoveryPlan:
    """Fail closed: a bad candidate never escapes as executable allocations."""
    rows=tuple(allocations)
    has_solution=solver.status in {"OPTIMAL","FEASIBLE"}
    if not has_solution:
        rows=()
    validation=invalid or (validate_allocations(scenario,rows) if has_solution else
                          Validation(valid=False,violations=("no feasible solution extracted",)))
    if has_solution and not validation.valid:
        rows=()
        solver=solver.model_copy(update={"status":"MODEL_INVALID"})
        has_solution=False
    objectives=objective_breakdown(scenario,rows) if has_solution else {}
    if has_solution:
        rank={(a.order_id,a.supply_id,a.route_id,a.dispatch_bucket):i+1
              for i,a in enumerate(candidate_arcs(scenario))}
        objectives["tie_break"]=sum(rank[a.order_id,a.supply_id,a.route_id,a.dispatch_bucket]*a.quantity for a in rows)
    allocated=defaultdict(int)
    for a in rows:
        allocated[a.order_id]+=a.quantity
    unmet={o.id:o.remaining-allocated[o.id] for o in scenario.orders}
    risks=["Proposal only: no customer consent or manager approval is established.",
           "Confirmed future supply can still be delayed or cancelled in simulation."]
    if any(unmet.values()):
        risks.append("Unfulfilled demand remains visible; operational escalation is required.")
    if scenario.hypothetical:
        risks.append("Hypothetical preferences affect modeling only; original commitments remain unchanged.")
    return RecoveryPlan(scenario=scenario,input_hash=scenario.fingerprint,strategy=strategy,
                        allocations=rows,unfulfilled=unmet,solver=solver,validation=validation,
                        objectives=objectives,assumptions=scenario.assumptions,risks=tuple(risks),
                        reasons=tuple(reasons))


def solve(scenario: Scenario | dict) -> RecoveryPlan:
    scenario=checked_scenario(scenario)
    started=perf_counter()
    model=cp_model.CpModel()
    arcs=candidate_arcs(scenario)
    orders={o.id:o for o in scenario.orders}
    routes={r.id:r for r in scenario.routes}
    variables={a:model.new_int_var(0,a.upper,f"x_{i}") for i,a in enumerate(arcs)}
    order_arcs=defaultdict(list)
    lot_arcs=defaultdict(list)
    route_arcs=defaultdict(list)
    shipment_arcs=defaultdict(list)
    for a in arcs:
        order_arcs[a.order_id].append(a)
        lot_arcs[a.supply_id].append(a)
        route_arcs[a.route_id,a.dispatch_bucket].append(a)
        shipment_arcs[a.order_id,a.route_id,a.dispatch_bucket].append(a)
    used={}
    for key,group in shipment_arcs.items():
        y=model.new_bool_var(f"shipment_{len(used)}")
        used[key]=y
        amount=sum(variables[a] for a in group)
        model.add(amount<=orders[key[0]].remaining*y)
        model.add(amount>=y)
    for s in scenario.supply:
        model.add(sum(variables[a] for a in lot_arcs[s.id])<=s.quantity)
    for (rid,b),group in route_arcs.items():
        model.add(sum(variables[a] for a in group)<=routes[rid].capacity[b])
    minimum_terms=[]
    customer_minima=defaultdict(int)
    customer_shortfalls=defaultdict(list)
    original_terms=[]
    unfulfilled_terms=[]
    split_terms=[]
    for o in scenario.orders:
        group=order_arcs[o.id]
        p=scenario.preference(o)
        total=sum(variables[a] for a in group)
        model.add(total<=o.remaining)
        on_time=sum(variables[a] for a in group if scenario.buckets[a.arrival_bucket]<=o.original_due_at)
        model.add(on_time>=o.mandatory_original_units)
        minimum=model.new_int_var(0,p.minimum,f"minimum_shortfall_{o.id}")
        immediate=sum(variables[a] for a in group if a.arrival_bucket<=p.min_bucket)
        model.add_max_equality(minimum,[0,p.minimum-immediate])
        minimum_terms.append((minimum,o.priority,p.minimum))
        if scenario.config.fairness == "minimax_customer_shortfall":
            customer_minima[o.customer_id]+=p.minimum
            customer_shortfalls[o.customer_id].append(minimum)
        original=model.new_int_var(0,o.remaining,f"original_shortfall_{o.id}")
        model.add(original==o.remaining-on_time)
        original_terms.append((original,1,o.remaining))
        unmet=model.new_int_var(0,o.remaining,f"unfulfilled_{o.id}")
        model.add(unmet==o.remaining-total)
        unfulfilled_terms.append((unmet,1,o.remaining))
        shipments=[y for (oid,_,_),y in used.items() if oid==o.id]
        if not p.split_allowed:
            model.add(sum(shipments)<=1)
        split=model.new_int_var(0,len(shipments),f"splits_{o.id}")
        model.add_max_equality(split,[0,sum(shipments)-1])
        split_terms.append((split,1,len(shipments)))
    delay_terms=[]
    cost_terms=[]
    tie_terms=[]
    for i,a in enumerate(arcs):
        delay=ceil(max(0,(scenario.buckets[a.arrival_bucket]-orders[a.order_id].original_due_at).total_seconds()))
        delay_terms.append((variables[a],delay,a.upper))
        cost_terms.append((variables[a],routes[a.route_id].unit_cost,a.upper))
        tie_terms.append((variables[a],i+1,a.upper))
    cost_terms.extend((y,routes[rid].shipment_cost,1) for (_,rid,_),y in used.items())
    terms=(minimum_terms,original_terms,unfulfilled_terms,delay_terms,cost_terms,split_terms,tie_terms)
    if scenario.config.fairness == "minimax_customer_shortfall":
        # ceil(10000 * sum(order shortfalls) / sum(order minima)), grouped by
        # customer. All numerator domains are <= 30*100000*10000+3000000,
        # comfortably within int64. Zero minima contribute a zero burden.
        ratios=[]
        for customer,minimum in sorted(customer_minima.items()):
            if minimum:
                ratio=model.new_int_var(0,10_000,f"customer_burden_{customer}")
                numerator=10_000*sum(customer_shortfalls[customer])+minimum-1
                model.add_division_equality(ratio,numerator,minimum)
                ratios.append(ratio)
        worst=model.new_int_var(0,10_000,"worst_customer_minimum_shortfall_bps")
        model.add_max_equality(worst,ratios or [0])
        terms=terms[:1]+([(worst,1,10_000)],)+terms[1:]
    objectives=objective_names(scenario)
    if any(sum(abs(c)*upper for _,c,upper in term)>10**15 for term in terms):
        raise ValueError("numerical objective bound exceeded")
    stages=[]
    rows=()
    final="UNKNOWN"
    for name,term in zip(objectives,terms):
        remaining=scenario.config.max_seconds-(perf_counter()-started)
        if remaining<=0:
            # Earlier proven stages provide a feasible incumbent, but the full
            # hierarchy has not been proven. Preserve that distinction.
            final="FEASIBLE" if rows or stages and stages[-1].status=="OPTIMAL" else "UNKNOWN"
            break
        expr=sum(v*c for v,c,_ in term)
        model.minimize(expr)
        solver=cp_model.CpSolver()
        solver.parameters.num_search_workers=1
        solver.parameters.random_seed=scenario.config.seed
        solver.parameters.max_time_in_seconds=remaining
        solver.parameters.max_deterministic_time=scenario.config.deterministic_time/len(objectives)
        status=_status(solver.solve(model))
        if status not in {"OPTIMAL","FEASIBLE"}:
            stages.append(SolverStage(name=name,status=status))
            # UNKNOWN never becomes infeasibility. A previous incumbent remains
            # a valid feasible proposal if a later stage exhausts its budget.
            if status=="UNKNOWN" and stages[:-1] and stages[-2].status=="OPTIMAL":
                final="FEASIBLE"
            else:
                final=status
                rows=()
            break
        rows=tuple(a.allocation(solver.value(variables[a])) for a in arcs if solver.value(variables[a])>0)
        value=int(round(solver.objective_value))
        stages.append(SolverStage(name=name,status=status,value=value,best_bound=solver.best_objective_bound))
        final=status
        if status!="OPTIMAL":
            break
        model.add(expr==value)
    result=SolverOutcome(status=final,version=ortools.__version__,elapsed_seconds=perf_counter()-started,
                         stages=tuple(stages))
    return make_plan(scenario,rows,result,"optimization",reasons=(
        ("Lexicographic priorities: weighted minimum shortfall, worst customer minimum-shortfall basis points, original deadline shortfall, unfulfilled units, delay, cost, splits, stable arc rank."
         if scenario.config.fairness == "minimax_customer_shortfall" else
         "Lexicographic priorities: minimum shortfall, original deadline shortfall, unfulfilled units, delay, cost, splits, stable arc rank."),
        "Each lower-priority stage fixes the proven integer optimum of every completed higher-priority stage.",
        "Dispatch is credited as delivery only at its modeled arrival bucket.",
    ))
