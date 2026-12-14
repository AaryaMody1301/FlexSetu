# Phase 7 verification · 14 December 2026

The clean base was main at `c2dac7cca59c2eb3504ea99aafb90cb958b2fae5`
after [PR #6](https://github.com/AaryaMody1301/FlexSetu/pull/6).
[Base CI](https://github.com/AaryaMody1301/FlexSetu/actions/runs/49079730428)
passed. The [protocol](phase-7-protocol.md) was committed at `792612b` before
running this study. [Commands and artifact definitions](phase-7.md) cover
Linux and Windows. Only Linux was exercised locally.

## What changed in the shortage experiment

The optimizer using recorded information lost 5,723 priority-weighted units.
FlexSetu lost 5,024. The reduction of 699 / 5,723 = **12.21%** falls short
of the 20% research target. There were 127 positive baseline cases and 13
zero cases. The latter all tied at zero. Across all 140 cases FlexSetu improved
48, tied 92 and worsened none against this comparator. Mean absolute-scale
reduction was 4.99 weighted units per case. The stratified paired bootstrap
95% interval was [3.60, 6.55]. The interval describes this synthetic design.
It cannot establish a field effect.

Each table entry averages 140 instances except the last column, which counts
proposals meeting all final minimums and all demand. Original fill counts
modeled arrivals by the initial deadline. Revised fill uses hypothetical
minimum and delay labels. Each case has three customers.

| Policy | Weighted loss | Minimums met | Original fill | Revised fill | Recovered |
|---|---:|---:|---:|---:|---:|
| FCFS | 50.14 | 1.36 | 45.39% | 59.62% | 17 |
| Priority allocation | 40.54 | 1.31 | 45.54% | 59.76% | 14 |
| Recorded optimizer | 40.88 | 1.29 | 45.54% | 60.10% | 13 |
| FlexSetu | 35.89 | 1.48 | 45.84% | 62.21% | 20 |
| Random targeting | 36.66 | 1.39 | 45.77% | 62.03% | 16 |
| Priority targeting | 34.83 | 1.49 | 45.85% | 62.55% | 21 |
| Idealized preference oracle | 34.11 | 1.51 | 45.88% | 62.93% | 24 |

All policies averaged 16.15 unfulfilled units. FlexSetu escalated 120 of 140
cases. Its average transport cost rose from 65.54 to 66.19 synthetic units
and splits rose from 0.64 to 0.81 versus the recorded optimizer. Loss had
a population standard deviation of 42.59 for FlexSetu and 41.56 for the
recorded optimizer. Zero inventory, full inventory, multiple resources, lead
time and no-flexibility cases had zero average benefit. No supply increase
or real savings can be inferred.

## Which questions helped

| Targeting | Attempts | Refusals | Gross reduction vs recorded | Net after contacts | Net per attempt |
|---|---:|---:|---:|---:|---:|
| FlexSetu | 252 | 108 | 699 | 447 | 1.77 |
| Random | 280 | 115 | 590 | 310 | 1.11 |
| Priority | 280 | 119 | 847 | 567 | 2.03 |

Each attempt costs one weighted utility unit, separately from transport
cost. Priority targeting beat FlexSetu on 18 cases, tied on 115 and lost
on 7. Random beat it on 7, tied on 115 and lost on 18. In transport-limited
seed 701120, all three orders have priority three and only 18 units can move
immediately. FlexSetu asked C and B. It sent all 18 to A, whose hidden minimum
was six. Priority targeting asked A and B, learned A's minimum and sent 18
to B. The respective shortfalls were 123 and 87. A refusal supplies no exact
quantity to either policy. These outcomes call for testing the assumed answer
distribution on a new corpus before changing the selection policy.

Pooled minimum satisfaction by priority (low to high) was 50/148, 65/128 and
92/144 for FlexSetu versus 37/148, 57/128 and 86/144 for the recorded optimizer.
The sample has no service history or real demographic attributes.

## Safety and latency

All 980 distinct policy results had valid proposals and zero observed constraint
violations. The 700 final CP-SAT solves returned OPTIMAL. The 280 heuristic
plans reported FEASIBLE. Every paired trial reproduced all non-timing decisions.
See the [980 rows](data/phase7-runs.csv) and [measured summary](data/phase7-summary.json)
for each scenario, family, paired comparator and timing distribution.

All seven scripted PostgreSQL tasks reached their expected outcomes, exceeding
the 95% task target for this small suite. Normal, timeout after acceptance and
transient retry reached monitoring. Revocation, cancellation and stale replan
prevented commitment. Permanent simulated ERP rejection escalated after local
commit. The four commits had 12/12 verified revisions with exact consent and
approval evidence. No unauthorized writes or original order mutations were
observed. Actual delivery was zero. Each disposable schema was removed.

Local median / nearest-rank p95 in milliseconds were 152.61 / 242.66 for
FlexSetu policy computation including ranking, 10.20 / 16.78 for its final
solve, 0.51 / 0.93 for simulation and 488.34 / 1505.31 for the seven workflow
scripts including a real retry wait. Timings depend on hardware and load.

Offline replay matched 36/36 actions, 18/18 applicable quantities and 36/36
complete records across six language labels. This known corpus measures parser
agreement only. Held-out model accuracy, live latency and active human time
remain unmeasured. No additional provider calls, cloud resources or personal
cost (₹0). The earlier live probe limit remains exhausted. Sponsored Enterprise
access is unavailable and hosting stays disabled.

## Engineering checks

| Check | Local result |
|---|---|
| Unmodified main | 806 passed in 98.87 s |
| Final suite | 843 passed, 0 failed, 0 skipped in 111.28 s, including 184 PostgreSQL cases |
| [Critical matrix](data/phase7-critical.json) | 45/45 across 21 test functions. Deliberate incomplete selection returned exit 1 |
| Browser | React build, seven axe scans, synthetic microphone and keyboard/mobile workflows, authenticated approval handoff without execution passed |
| Voice and audio | 16 Chromium checks and 16 audio checks passed |
| Packaging | Lock check, frozen sync, source archive, wheel and isolated wheel Uvicorn smoke passed. HTTP 200 on the workspace and offline Phase 7 health without ADK or Gen AI SDKs |
| Dependency checks | npm audit reported zero known vulnerabilities. pip-audit 2.9.0 found none in 63 applicable locked Python packages |

Environment used Linux, Python 3.12.14, uv 0.13.9, PostgreSQL 16.2 on loopback,
Node 24.22.3, npm 11.19.1, OR-Tools 9.15.6755 and SimPy 4.1.2.
No new application dependency. Both pytest runs emitted three warnings from
Starlette/httpx, AnyIO and the intentional invalid-preference test.
The [Phase 6 browser commands](phase-6-verification.md) were repeated.
The loopback test port in this environment was 55432.

Additional verification commands run from the repository root

```bash
npm --prefix frontend audit
uv export --frozen --extra dev --extra live --no-emit-project --no-hashes -o artifacts/requirements.txt
uvx --from pip-audit==2.9.0 pip-audit --disable-pip --no-deps -r artifacts/requirements.txt
uv build
git diff --check origin/main
```

### Defects and negative controls

- The comparison previously scored the initial preference even when the
  simulator received a later requirement change. The scorer now applies changes
  in event order after planning. A regression test verifies unchanged decisions.
- A reversed split such as “30 tomorrow, 10 today” could be misread as 30 today.
  The bounded offline parser now requests clarification for unsupported order,
  ambiguous corrections, invalid numeric forms and out-of-range quantities.
- A committed revision with a missing authorization timestamp fails audit.
  Negative controls also corrupt inputs, contacts, solver evidence, allocation,
  delivery, metrics and replay identity. The checker rejects these reports.
- The first matrix configuration expected one shared-capacity test. The code
  actually runs both stock and future-only parameters. The gate rejected that
  run even though 842 tests passed. The corrected matrix requires both variants
  and has a regression test for the count.

A second full qualification from the isolated installed wheel reproduced all
980 CSV rows, the non-timing decision digest and the paired interval from the
source run. The tracked-file scan found no matching credential patterns in
171 files. All 92 checked relative documentation links resolved.
