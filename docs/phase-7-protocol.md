# Phase 7 protocol · 14 December 2026

Frozen before the first Phase 7 corpus run. The local acceptance test covers
synthetic proposals and safety, separately from business research targets.
Retain Phase 2's original artifacts. All inputs are synthetic. External calls
and hosted Enterprise stay disabled. No key or billing is needed.

## Paired trial

Use seeds 701000 through 701139 in order. Cycle through 14 families ten times.
The first ten use the Phase 2 corpus generator in its declared order. For
the remaining four start with that generator's partial shortage case.

1. Protect up to five initial units for order C, reducing free stock by exactly
   that amount.
2. Set local transport lead time to one bucket.
3. Apply customer B refusal before the first dispatch.
4. At bucket one, change C's modeled minimum to its full quantity due in that
   bucket. Score all policies against that final requirement. Never expose
   this event to a policy before solving.

Retain three orders and three daily buckets. Delay and cancellation families
force a one-bucket delay or cancellation of future replenishment. Seven policies
use the same forecasts, original commitments, realizations and evaluation truth
per instance. FCFS, priority and the recorded optimizer get only existing
information. Intelligent, random and priority targeting each have two available
contacts, one question per order. Each attempt costs one synthetic unit of
weighted-shortfall utility including refusals. The oracle sees complete initial
preferences only and is an idealized reference. No policy sees future events.

Run twice. Count invalid or missing solutions, mismatched inputs, outcomes,
realized deliveries or replay decisions and any exposed execution authority
as failures. Compare all non-timing row fields. Do not count repeats as new
samples. Report losses for every pair, including regressions. The primary
contrast is recorded optimizer minus FlexSetu, using the same weighted unmet
minimum definition as Phase 2. Use aggregate relative reduction on nonzero
baseline pairs, separate absolute deltas for zero denominators and a paired
95% percentile interval for mean absolute change with 2,000 draws, seed 7,
resampling within family. A 20% reduction is a research target only.

Use the arithmetic median and nearest-rank p95 for observed latency. Report
priority segment customer minimum satisfaction by pooling the one-order
customers within each priority value. No historical service data exist.
Transport cost and outreach utility use distinct scales. Report net outreach
benefit as paired loss reduction less contact cost. Count recovered and
escalated proposals separately. Escalation is never delivered service.

## Critical safety and task outcomes

Require all designated failure tests to run and pass with no skips.
Include unfulfillable demand, bad solver output, replayed requests, stale or
revoked evidence, concurrent decisions, provider failure, multilingual ambiguity,
injection, disconnection, unauthorized access and simulated ERP failure.
Require zero invalid allocations and zero observed unauthorized writes.
Check each committed order revision against exact consent and manager approval.
The seven fixed database workflow scripts define the task denominator. Score
only the expected terminal result with conservation and cleanup verified.
Report monitoring, safe invalidation and escalation separately. Target at
least 95% task success, with all seven required for the local safety gate.

The existing 36 multilingual text cases measure deterministic replay only.
Report exact action and applicable quantity agreement, plus complete record
agreement. No tuning claim, model score or live latency is inferred. The
prior live trial exhausted its bounded probe budget. The 98% held-out model
accuracy and 50% active human time targets remain unmeasured.
