# Phase 2 measured benchmark results — 2 December 2026

100 synthetic scenarios, seven paired strategies each: **700 runs**. Seed **20261202**; ten declared disruption families, ten instances per family. The first run took **16.808 seconds** on this Linux/Python 3.12.14 workspace. A second complete run reproduced every non-latency input, decision, solver outcome, contact, realization and metric. Runtimes vary by machine.

Artifacts: [full JSON](data/benchmark.json), [per-run CSV](data/benchmark.csv), [fixture demonstration](data/demo.json). The JSON includes original inputs, separate true synthetic preferences, final hypothetical maps, allocations/deliveries, source hashes, solver stages and objectives. The packaged API summary contains the same aggregates.

| Strategy | Mean weighted unmet ± population SD | Mean customer minima met / 3 | Original on-time fill | Contacts | Recovered / escalated |
|---|---:|---:|---:|---:|---:|
| fcfs | 50.65 ± 43.82 | 1.34 | 47.209% | 0.00 | 13 / 87 |
| priority | 42.53 ± 40.39 | 1.37 | 47.209% | 0.00 | 13 / 87 |
| recorded_optimizer | 42.63 ± 40.31 | 1.36 | 47.209% | 0.00 | 13 / 87 |
| flexsetu | 35.40 ± 41.42 | 1.55 | 47.209% | 1.76 | 17 / 83 |
| random_targeting | 38.69 ± 41.43 | 1.48 | 47.209% | 2.00 | 14 / 86 |
| priority_targeting | 34.82 ± 41.64 | 1.58 | 47.209% | 2.00 | 17 / 83 |
| oracle_idealized | 34.61 ± 41.73 | 1.58 | 47.209% | 0.00 | 17 / 83 |

FlexSetu reduced aggregate mean weighted unmet minimum by **7.23 units (16.96%)** versus recorded-information optimization, and by **15.25 (30.11%)** versus FCFS. The predefined **20% research target versus the recorded optimizer was not met**. Among the 100 paired comparisons with the recorded optimizer, 42 improved, 58 tied, and none worsened on this metric. Scenario-level relative reductions use only nonzero denominators and are reported separately in JSON/CSV; the ratio of aggregate means is not the mean of those relative reductions.

Priority-only targeting had lower mean loss (34.82) than intelligent targeting (35.40), with 2.00 rather than 1.76 contacts. Intelligent targeting used more computation to evaluate questions and did not dominate every policy. The idealized oracle scored 34.61, and is not claimed as a general objective bound or an achievable production outcome.

| Strategy | Hypothetical revised fill | Mean transport cost | Mean splits | Mean benefit/contact vs recorded | Policy / final solver / simulation latency (ms) |
|---|---:|---:|---:|---:|---:|
| fcfs | 56.770% | 60.65 | 0.78 | n/a | 0.416 / 0.167 / 0.593 |
| priority | 57.131% | 60.73 | 0.78 | n/a | 0.380 / 0.152 / 0.486 |
| recorded_optimizer | 57.121% | 60.25 | 0.55 | n/a | 9.216 / 8.787 / 0.508 |
| flexsetu | 59.044% | 60.85 | 0.70 | 4.189 | 123.570 / 9.014 / 0.451 |
| random_targeting | 58.265% | 60.71 | 0.70 | 1.970 | 9.678 / 8.860 / 0.491 |
| priority_targeting | 59.202% | 60.95 | 0.75 | 3.905 | 9.861 / 9.080 / 0.515 |
| oracle_idealized | 59.192% | 60.97 | 0.75 | n/a | 9.809 / 9.344 / 0.492 |

All strategies had mean remaining unfulfilled demand **21.01 units** and quantity-weighted mean delivered-unit delay **541.316 minutes**. Delay excludes undelivered units, which remain visible in the unfulfilled metric. Original on-time fill is the mean of per-scenario ratios, not a pooled unit ratio. Transport costs are synthetic integer units; contact costs in this corpus are zero utility units. Benefit/contact is the mean only among runs with at least one contact (null otherwise); no human-time or financial savings were measured.

The two greedy strategies returned FEASIBLE in all 100 instances each; all five optimizer-based strategies returned OPTIMAL in all 100 each. Independent validation found **0 invalid plans, 0 solver failures and 0 simulated constraint violations**. Safe escalations in the table are unresolved service outcomes, not omitted cases or false recovered results. Counts include normal, cancelled, delayed, uncertain, transport-limited and insufficient-supply cases. No strategy can repair missing physical stock by learning preferences.

## Original three-customer fixture

The actual solver independently returned A=20, B=10, C=30 today under the modeled synthetic flexibility. FCFS returned A=40, B=20, C=0. Tomorrow supplies the remaining 40 units. No expected allocation was hardcoded or read from the illustrative plan table.

| Strategy | Today A / B / C | Minima met | Weighted unmet | Original on-time fill | Contacts |
|---|---:|---:|---:|---:|---:|
| fcfs | 40 / 20 / 0 | 2/3 | 30 | 60% | 0 |
| priority | 40 / 20 / 0 | 2/3 | 30 | 60% | 0 |
| recorded_optimizer | 0 / 30 / 30 | 2/3 | 20 | 60% | 0 |
| flexsetu | 20 / 10 / 30 | 3/3 | 0 | 60% | 2 |
| random_targeting | 20 / 10 / 30 | 3/3 | 0 | 60% | 3 |
| priority_targeting | 20 / 10 / 30 | 3/3 | 0 | 60% | 3 |
| oracle_idealized | 20 / 10 / 30 | 3/3 | 0 | 60% | 0 |

FlexSetu needed two simulated contacts in this demonstration; the random/priority policies used three. All plans deliver 60% of originally ordered units today. Improved minimum satisfaction redistributes the same 60 units; it does not increase original on-time unit fill. These are proposals evaluated against the same hypothetical truth, never actual consent.

## Limits

This corpus has three customers per instance, mostly zero-lead local routes and minimum-quantity questions. Multiple SKUs/warehouses and some recorded information are included; the broader route/lead/substitution/five-question support is covered by separate engine tests. Distributions and refusal probabilities are uncalibrated. Plans remain static during disruptions; the twin does not automatically retry a missed departure. No confidence interval, customer adoption, production savings, measured human-time reduction, live voice accuracy or external integration is claimed. See [methodology](benchmark-methodology.md) and [verification](phase-2-verification.md).
