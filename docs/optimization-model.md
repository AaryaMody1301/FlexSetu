# Phase 2 optimization model

The implementation is a single-process, offline OR-Tools CP-SAT integer model.
It proposes allocations; no allocation, preference, solver status or validation
result creates customer consent or authorizes execution.

## Inputs and eligible paths

`Scenario` carries an immutable original order view, explicit UTC bucket
timestamps, remaining demand, identifiable supply lots, route capacities/costs,
source versions, assumptions and a bounded model configuration. The SHA-256 of
canonical normalized input accompanies every plan. A PostgreSQL projection also
records the database MVCC snapshot and row versions. Equal timestamps normalize to
UTC before hashing. Physical quantities are integers, capped at 100,000 per
record; an oversized database projection is rejected rather than truncated.

For order o, supply lot s, route r and departure bucket b, create integer
`x[o,s,r,b] >= 0` only when:

- The lot is ON_HAND or CONFIRMED and is available by b. UNCERTAIN, CANCELLED and
  already RECEIVED metadata cannot back guaranteed planning supply.
- A restricted held lot belongs to o; free stock excludes all reserved units.
- SKU and origin warehouse match the original order or an explicitly modeled
  preference within that order's public supported catalogue.
- Route origin equals the supply warehouse and route destination equals the
  order's destination warehouse. Local delivery also needs an explicit route.
- Arrival `a = b + route.lead_buckets` is inside the horizon and maximum modeled
  delay. Lead times are bucket offsets, not continuous vehicle travel estimates.

There is one outbound route, with no intermediate transshipment. Separate lots
are disjoint quantities. Their identities must not represent the same physical
stock twice. The PostgreSQL adapter enforces this by splitting on-hand into free
stock and owner-restricted holds, and omitting RECEIVED supply metadata.

Without a recorded or hypothetical preference, the modeled minimum is the entire
remaining quantity, due in the first bucket at/after the original deadline (or
the last horizon bucket if the deadline lies beyond it). For maximum delay, the
anchor is the last bucket at/before the original deadline, possibly -1; latest
arrival index is that anchor plus `max_delay`. Explicit minimum requirements
are soft evaluation objectives. `mandatory_original_units` is a separate hard
synthetic constraint by the original timestamp, never an inferred authorization.

## Constraints

For each order: `sum(x) <= quantity - delivered`.
For each supply lot: `sum(x) <= lot.quantity`.
For each route and departure bucket: `sum(x) <= route.capacity[b]`.
Original mandatory arrivals must total at least `mandatory_original_units`.

Binary shipment indicator y is one exactly when a shipment group
`(order, route, departure bucket)` has positive units. Multiple lots can share a
shipment. A modeled split prohibition permits at most one such group; partial
fulfillment still remains possible and its shortage remains visible. All policies
share this convention. A partial proposal never establishes authorization for a
partial real delivery.

Each order has explicit nonnegative unfulfilled quantity
`u = remaining - sum(x)`. Minimum shortfall is
`m = max(0, modeled_minimum - arrivals_by_minimum_bucket)`. These slack variables
permit valid best-effort proposals. Hard mandatory constraints can still make
the complete model genuinely INFEASIBLE; the solver does not silently relax them.
Dispatch counts toward service metrics only after modeled arrival.

## Exact objective hierarchy

Minimize these seven integer expressions in order:

1. Sum of `order.priority * minimum_shortfall`.
2. Remaining units not arriving by their immutable original timestamp.
3. Total remaining unfulfilled demand at the horizon.
4. Quantity-weighted positive delay in seconds, rounded up per unit.
5. Integer transport unit costs plus shipment setup costs.
6. Additional shipment groups beyond the first per order.
7. Quantity-weighted stable rank of eligible arcs sorted by order, lot, route
   and bucket.

Each OPTIMAL stage is fixed by equality before the next stage is solved. There
are no arbitrary giant penalty weights combining objectives. Lower costs cannot
compensate for worse minimum shortfall; a cost or split objective can worsen
relative to a different policy. Synthetic priorities and costs are declared
evaluation assumptions, not manager approval or customer consent.

Costs are already integer-scaled units supplied by the caller (for example cents,
or the benchmark's expressly nonmonetary cost units). No floats enter the integer
objective. Before solving, each linear expression's conservative domain bound
`sum(abs(coefficient) * upper_bound)` must be at most 10^15. Python computes this
bound without fixed-width overflow; 10^15 is below int64 and exact binary64 integer
limits. An ancient deadline with large quantities is rejected if delay exceeds
that bound. Scenario admission also caps dimensions and candidate construction
work at 100,000 order-lot-route-bucket combinations.

## Outcomes, determinism and validation

Single-worker CP-SAT uses a fixed seed. The total wall budget defaults to two
seconds (maximum five); each stage gets an equal share of the configured
deterministic-time budget (one-seventh by default, one-eighth with fairness). Model construction has a finite candidate-work bound.
Stages record status, integer objective and best bound; plans record OR-Tools
version and elapsed time. Wall time and measured latency vary across machines.

OPTIMAL means every stage was proven. FEASIBLE means a validated incumbent exists
without a proof of the complete hierarchy. A later UNKNOWN retains a previously
proven-stage incumbent as FEASIBLE; an initial UNKNOWN has no allocations and is
not a proof of infeasibility. INFEASIBLE and MODEL_INVALID have no allocations.
All five outcomes receive explicit tests, including injected statuses. Only
OPTIMAL/FEASIBLE solutions are extracted. The stable rank objective can itself
have ties; fixed seed, single worker and identical environment produce the tested
repeatability, rather than a claim of a unique mathematical solution for all data.

`validation.validate_allocations` independently reconstructs demand, lot use,
reservation ownership, SKU/warehouse eligibility, route endpoints, timing,
capacity, mandatory arrivals and split limits using plain Python. It does not
read CP-SAT variables or reuse candidate-arc construction. Invalid output is
stripped and marked MODEL_INVALID. Simulation validates again and checks the
input hash. Small exhaustive enumeration verifies all seven objective terms;
seeded random tests check solver and baseline conservation.

FCFS and priority baselines use the same eligible paths and independent validator.
They consume owner-restricted holds before shared stock at equal arrival, then
prefer cheaper equal-arrival routes. A greedy mandatory failure returns UNKNOWN,
not a false proof that the global model is infeasible.

## Phase 4 optional customer fairness

Set config.fairness=minimax_customer_shortfall to add a second objective after the
proven weighted-minimum optimum. For customer c, let M_c be the sum of their order
minima and U_c the sum of per-order minimum shortfalls. Minimize
max_c ceil(10000 U_c / M_c), omitting customers with M_c=0 (zero burden).
Aggregating per customer prevents a customer with more orders from being treated
as multiple independent people. Both numerator and ceiling use bounded integer
CP-SAT expressions; independent Python arithmetic recomputes the metric. With at
most 30 orders of 100000 units, a customer's ratio numerator is at most 3e10,
well within checked integer bounds. Costs/other objective bounds remain checked.

This policy adds an eighth sequential stage. Every proven higher-priority optimum
is fixed before optimizing the next stage. Weighted priority is never traded for
fairness, and a merely feasible/unknown stage is not described as a proof. The
explicit fairness policy is recorded alongside model_version=lexicographic-v1;
the default none is omitted from serialization, retaining legacy fingerprints and
all seven default stages. Fairness grants no consent or execution authority.

In the three-order, two-customer example, minima are 2/2/4, the first two orders
belong to one customer, and four units are available. Both policies have weighted
unmet minimum 4. Default allocation has worst-customer shortfall 10000 basis
points; opt-in fairness yields 5000, while the final tie-break cost increases 6→8.
No claim that all objectives improve together. Twenty-five seeded tiny exhaustive
cases independently verify all eight objective values in tests/test_fairness.py.

Reproduce the measured example on Linux or Windows with:

```bash
uv run --frozen --extra dev python -m flexsetu optimize fixtures/phase4_fairness_001.json
uv run --frozen --extra dev python -m flexsetu optimize fixtures/phase4_fairness_001_enabled.json
```

See data/phase4-fairness.json. Published Phase 2 benchmark artifacts remain unchanged;
this small example is not a remeasurement of its 100-instance corpus.
