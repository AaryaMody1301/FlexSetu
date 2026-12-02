# Phase 2 digital twin

`flexsetu.simulation` uses SimPy 4.1.2 to execute isolated, in-memory recovery
proposals. It never connects to PostgreSQL, records a delivery in the source
database, creates consent, or executes an approved plan. The model is a synthetic
experiment, not a calibrated prediction of customer or supplier behavior.

`simulate(plan, SimulationConfig(...))` revalidates the input scenario, its hash
and the allocations independently before creating the SimPy environment. Only
plans with a solution status (`OPTIMAL` or `FEASIBLE`) can be simulated. An invalid
plan fails closed; `UNKNOWN` does not become an infeasibility result.

Each supply lot has an identity-derived random stream, seeded with SHA-256 of the
trial seed and lot ID. Consequently, strategies using different allocations see
identical realized supply under a paired trial. The proposal already exists
before these draws occur. The static execution policy never sees future random
outcomes and does not replan using hindsight.

## Events and boundaries

SimPy processes wait for their event times. Event creation is sorted by bucket,
event class and stable reference. At an identical timestamp, the order is:

1. Inventory/replenishment availability and supply disruption observations.
2. Modeled requirement changes and simulated customer refusal.
3. Transport departure, limited by actual available stock and route capacity.
4. Delivery completion after the route lead time.
5. Planning-horizon checkpoint and unfulfilled-demand reporting.

A dispatch is not counted as delivery. A refused proposal blocks that customer's
subsequent dispatches, but does not destroy units already in transit. Requirement
changes affect only separate modeled preferences and cannot retroactively change
a minimum deadline before the observation time. Original quantities and original
deadlines remain intact.

Deliveries exactly at a deadline count as on time. The runner drains events with
`while env.peek() <= horizon: env.step()`; this deliberately includes normal
events exactly at the final bucket, which a numeric `env.run(until=horizon)`
would omit. A one-bucket horizon still executes events at time zero.

Confirmed and uncertain future lots can be delayed or cancelled. Uncertain lots
may become available in the twin but cannot back a guaranteed planning allocation.
Already-received supply metadata is excluded to avoid counting it again as a new
receipt. Optional per-lot overrides permit deterministic adverse examples.
Cancelled or late replenishment cannot support an earlier planned departure;
that departure fails visibly, and its demand remains unfulfilled. This first
digital twin uses a static plan: it does not automatically reschedule a missed
departure when delayed stock eventually arrives.

## Conservation and measurements

After every state-changing event, the twin checks, for each lot:

```
received = remaining_inventory + departed
departed = completed_deliveries + in_transit
```

Inventory remains nonnegative; completed demand never exceeds remaining ordered
units. Dispatch route usage is bounded by its per-bucket capacity. Lots reserved
for an order retain the allocation restrictions verified before simulation.

The result contains completed allocations, an event timeline, supply realization
hash, remaining inventory, in-transit quantities, conservation violations, measured
simulation/solver latency, and `RECOVERED` or `ESCALATED`. Recovery requires all
modeled minima and remaining demand to be met; it does not imply real consent or
that an original deadline shortfall has disappeared.

`evaluate_metrics(scenario, deliveries, truth)` permits identical, separately held
synthetic preferences to score every strategy. The truth affects evaluation only.
Original on-time fill uses original quantity and original timestamps. Hypothetical
revised fill counts the minimum by its modeled minimum deadline and the remaining
quantity by its modeled maximum-delay deadline, without double counting units.
Maximum delay is an offset from the last bucket at or before the original
deadline. Customer minima satisfaction requires every affected order of the
customer to meet its minimum. Weighted unmet minimum uses the same priorities
across strategies. Delay is quantity-weighted over actually delivered units;
unfulfilled units remain a separate metric. Recovery cost uses integer modeled
transport and shipment costs, not asserted financial savings. Shipment groups
are `(order, route, dispatch bucket)` and excess groups count as splits.

Historical `delivered` quantities have no delivery timestamps in the planning
contract. If any are nonzero, fill ratios are reported as unknown (`null`) and
`historical_on_time_unknown_units` discloses the missing evidence. No on-time
history is invented. Current PostgreSQL snapshots have no completed-delivery
ledger and therefore load historical delivered quantity as zero explicitly.

## Bounds and limitations

Scenario contracts cap orders, lots, routes, buckets, expression bounds and
candidate work. Configurations cap disruption probabilities to integer basis
points, delay to 23 buckets, overrides to 80, and requirement/refusal events to 30.
All references and event horizons are validated before execution. The maximum
planning span is 31 days; no open-ended simulation loop is exposed.

This phase models one outbound route from an eligible supply warehouse to the
order's destination warehouse, with explicit lead time and dispatch capacity.
It does not implement intermediate transshipment, a vehicle-routing solver,
lost/damaged cargo, receiving into PostgreSQL, autonomous replanning or production
consent. Supplier probability assumptions are synthetic and uncalibrated.

The reproducible CLI/API commands are documented in the README and benchmark
methodology. Boundary, adverse-disruption, paired-seed and conservation tests are
in `tests/test_simulation.py`.
