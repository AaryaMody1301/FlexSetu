# Phase 2 synthetic benchmark methodology

The experiment measures proposal quality under controlled synthetic assumptions.
It does not measure actual consent, customer adoption, human working time, live
voice accuracy, real financial savings or production integration performance.
The research target of a 20% reduction in weighted unmet minimum is not an
acceptance rule for the observed numbers.

`flexsetu.benchmark` compares seven strategies: chronological FCFS, chronological
priority allocation, CP-SAT using recorded information, FlexSetu using intelligent
synthetic elicitation, random targeting, priority targeting, and an idealized
complete-information oracle. The three elicitation policies receive identical
question catalogues, answer tables, contact budgets and maximum contacts per
customer. Intelligent targeting can stop before consuming its budget when no
positive expected net benefit remains. Random and priority targeting consume their
budget when eligible questions remain; their actual contacts are reported.

The baseline policies and recorded-information optimizer receive exactly the same
`Scenario`. Neither receives held-out preferences. Public question distributions
are constructed without reading the hidden answer. A simulated contact reveals
only the selected question's answer. The oracle receives all synthetic preferences
and is labeled an idealized information reference. No general objective bound is
claimed: its information changes modeled preferences and feasible paths, while
later disruptions and competing objectives can change realized outcomes.

All plans use the same original orders, supply forecast, routes, capacity, cost
model and horizon. Each strategy is simulated after planning using the same seed;
the simulator derives a separate deterministic random stream from each supply lot
identity. Each row records the shared forecast hash, immutable commitments hash,
realization hash and its actual plan-input hash. The benchmark checks physical
constraints independently and reports failed or unresolved plans without claiming
that a solver timeout proves infeasibility. Simulation is not attempted for a
non-solution, and its latency remains null in that case.

Partial deliveries and split shipments are proposal conventions shared by every
strategy. Allocating stock never establishes customer authorization. Recorded
`split_allowed` and allowed paths remain modeling constraints; hypothetical
relaxations never change original orders or produce actual consent.

## Corpus and frozen seeds

`run_benchmark(count=100, seed=20261202)` produces 100 instances and seven paired
strategy runs per instance. The seed for instance `i` is `20261202 + i`. Ten
families repeat in fixed order, with seeded quantities, priorities and synthetic
minimum answers:

1. Zero immediate stock and insufficient future receipts.
2. Full inventory, where elicitation cannot improve physical service.
3. A partial shortage with adequate confirmed future receipts.
4. Insufficient replenishment.
5. Confirmed supply delayed by one bucket after planning.
6. Confirmed replenishment cancelled after planning.
7. Uncertain supply, excluded from guaranteed planning.
8. Multiple SKUs and warehouses, with one recorded preference already known.
9. Bounded dispatch capacity.
10. No true additional flexibility: simulated customers refuse minimum questions.

Each instance has three orders with 10–40 units and integer priority 1–3. The
three bucket timestamps are 24 hours apart, beginning at the original deadline.
Local routes have zero lead time; route and lead-time extensions receive separate
engine tests. Transport unit cost is one synthetic cost unit per unit delivered,
plus two synthetic units per shipment. These assumptions do not represent money
saved at a real company. The corpus uses two contacts per policy and at most two
contacts per customer. Public minimum-question outcomes are one-third of ordered
quantity, one-half of ordered quantity, or refusal, with equal integer weights.
These are uncalibrated modeling assumptions. The hidden truth selects among those
two minimum levels and the full original quantity; a full-quantity customer
refuses. Contact utility cost is zero in this corpus and reported separately from
transport recovery cost. Other positive-cost cases are tested by the negotiation
component.

Planning never sees supplier delays or cancellations before solving. This is a
static-plan stress experiment, not a policy that replans after each observed
event. A shipment scheduled before its realized supply arrives fails visibly.
The event simulator retains conservation and unmet-demand evidence.

## Metrics and reporting

Evaluation uses the same held-out true synthetic preference table for every
strategy, including baselines. This scores how well a proposal would satisfy the
synthetic requirements and does not authorize a baseline's proposed partial
delivery.

- Original on-time fill divides units arriving by the original deadline by
  original ordered units. More satisfied minima do not imply higher original fill.
- Revised on-time fill is a separately labeled hypothetical metric: the minimum
  portion is due at its minimum bucket and the remaining portion at its modeled
  maximum-delay deadline.
- Customer minima satisfaction requires all modeled orders for that customer to
  meet their minima. Weighted unmet minimum sums priority times each order's
  positive minimum shortfall. This corpus has one order per customer.
- Remaining unfulfilled demand, quantity-weighted delay among delivered units,
  transport recovery cost and additional split shipments are reported separately.
- Actual simulated contacts, contact utility cost, weighted-unmet reduction per
  contact, solver status, solver latency, complete policy computation latency,
  simulation latency, independent constraint violations and recovered/escalated
  outcomes accompany every row.
- Absolute weighted-unmet reductions are reported against FCFS and the
  recorded-information optimizer. Relative reductions use that scenario's baseline
  loss as denominator; a zero denominator produces null, not infinity or a made-up
  percentage. Negative reductions are retained.

JSON includes complete inputs, true evaluation preferences, per-strategy
allocations and realized deliveries, contact records, seeds, model versions,
aggregates and failure cases. CSV has one scalar row per scenario and strategy.
Aggregates report sample counts, arithmetic means, population standard deviations,
minimum and maximum. Solver and simulation runtimes naturally vary across machines
and repeated runs; deterministic assertions compare decisions, outcomes and
contacts while excluding measured elapsed time. No failed case is silently
removed from aggregate denominators.

The mandatory demonstration loads both existing repository fixtures and checks
that their quantities agree. Its solver does not read their illustrative plans.
Its three-contact budget and public answer distributions are reported separately
from the two-contact corpus experiment. See `phase-2.md` for exact Linux and
Windows reproduction commands, and `benchmark-results.md` for observed evidence.
