# Phase 2 — optimization and digital twin

Implemented as v0.2.0 on `phase-2-optimization-digital-twin`, based on verified
merged Phase 1 commit `f72fbfffcd2fc21df0a53e73e8c2c44749340ea7`. PR #1 is merged;
there is no dependent unmerged Phase 1 branch. No pull request is merged by this
phase's publication workflow.

## Delivered scope

- Strict planning contracts and a read-only REPEATABLE READ PostgreSQL projection.
- Actual CP-SAT lexicographic recovery, explicit shortages, all five statuses,
  independent feasibility checks and bounded deterministic settings.
- Multiple SKUs/warehouses, order-owned stock holds, explicit outbound routes,
  dispatch capacity, lead times and supported modeled substitutions.
- FCFS, priority, recorded-information optimization, intelligent/random/priority
  synthetic targeting and idealized complete-information oracle comparisons.
- Five question types: minimum quantity, split, delay, alternative warehouse and
  substitute. Integer-weight synthetic answer distributions, exact utility ranking,
  contact budgets/customer caps, duplicate prevention, refusal, recalculation and
  early stopping. Contact costs are synthetic utility penalties.
- Real SimPy discrete events with paired seeded supply disruption, refusal,
  changing modeled requirements, inclusive deadline boundaries and conservation.
- JSON/CSV evidence for 100 scenarios and 700 strategy runs, plus the original
  fixture demonstration, CLI commands and bounded local FastAPI calculations.

All outputs are proposals with `authorized_for_execution=false`. Original orders,
recorded preferences, hypothetical flexibility, proposed arrivals and actual
authenticated consent remain separate. Actual consent capture and approval are
unimplemented. Database snapshots do not infer preferences from original_terms or
order revisions. Current Phase 1 has no delivery ledger: holds remain undelivered
demand, and historical delivered units are explicitly projected as zero.

## Reproduce on Linux/macOS

Install Python 3.12 and uv 0.13.9, then:

```bash
git clone https://github.com/AaryaMody1301/FlexSetu.git
cd FlexSetu
git checkout phase-2-optimization-digital-twin
uv sync --frozen --extra dev
uv run --frozen --extra dev python -m flexsetu scenario
uv run --frozen --extra dev python -m flexsetu optimize
uv run --frozen --extra dev python -m flexsetu optimize --hypothetical-demo
uv run --frozen --extra dev python -m flexsetu rank-questions
uv run --frozen --extra dev python -m flexsetu simulate --seed 17 --delay-bps 10000
uv run --frozen --extra dev python -m flexsetu demo --budget 3 --seed 0
uv run --frozen --extra dev python -m flexsetu benchmark --count 100 --seed 20261202 --output artifacts/benchmark
uv run --frozen --extra dev python -m flexsetu scenario > artifacts-scenario.json
uv run --frozen --extra dev python -m flexsetu optimize artifacts-scenario.json
```

`scenario`, optimization, ranking, comparison, simulation and benchmarks need no
database or inference key. `--hypothetical-demo` explicitly uses complete synthetic
preferences; the default optimizer sees only recorded inputs. It grants no consent.
For a different scenario pass a validated Scenario JSON file to optimize/simulate.
`rank-questions [file]` accepts the same request shape as its HTTP operation.
`compare` is an alias for the fixture demonstration. Custom paired experiments use
the pure Python `benchmark.compare` function with separately held evaluation truth.

## Reproduce on Windows PowerShell

```powershell
git clone https://github.com/AaryaMody1301/FlexSetu.git
Set-Location FlexSetu
git checkout phase-2-optimization-digital-twin
py -3.12 -m pip install uv==0.13.9
uv sync --frozen --extra dev
uv run --frozen --extra dev python -m flexsetu optimize --hypothetical-demo
uv run --frozen --extra dev python -m flexsetu rank-questions
uv run --frozen --extra dev python -m flexsetu simulate --seed 17 --delay-bps 10000
uv run --frozen --extra dev python -m flexsetu demo --budget 3 --seed 0
uv run --frozen --extra dev python -m flexsetu benchmark --count 100 --seed 20261202 --output artifacts/benchmark
```

Windows commands are documented, not claimed as executed. Use PowerShell 7 UTF-8
output when saving JSON. `artifacts/` is ignored; do not overwrite committed
evidence merely to rerun an experiment. Latencies naturally differ on each run.

## PostgreSQL and HTTP

Use the README's existing isolated local app/test database setup. Save a request
containing `buckets` as aware ISO timestamps and optional `incident_id` to
`artifacts/snapshot-request.json`. The CLI
`uv run --frozen --extra dev python -m flexsetu snapshot artifacts/snapshot-request.json`
returns a consistent versioned Scenario without writing anything. Missing records,
oversized projections and irreconcilable stock holds fail closed.

Start the trusted local development service:

```bash
uv run --frozen --extra dev python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8765
```

| Method/path | Input and result |
|---|---|
| GET `/v1/planning/demo` | Recorded-only fixture Scenario; no hidden answer table |
| POST `/v1/planning/snapshot` | SnapshotRequest with buckets/optional incident; PostgreSQL read only |
| POST `/v1/planning/plans` | `{scenario, strategy}`; strategy optimizer/fcfs/priority; validated proposal |
| POST `/v1/planning/questions` | `{scenario, questions, contacted?, refused_customers?}`; ranked what-if questions |
| POST `/v1/planning/simulations` | `{plan, config?}`; isolated execution timeline and metrics |
| POST `/v1/planning/compare` | `{budget:0..3, seed}`; seven fixture strategies with explicit evaluation truth |
| GET `/v1/planning/benchmarks` | Packaged verified corpus summary, not an expensive live benchmark |

POST is used for structured calculations only. There are no inventory, consent,
approval or execution mutation endpoints. Existing Phase 1 read paths and trusted
import/reservation CLI operations remain available. Health/capability/readiness
phase metadata now reports Phase 2. Plans include full inputs, versions/hash,
allocations, unfulfilled demand, status/stages/bounds, objective breakdown,
validation, assumptions, risks and reasons.

Calculation bodies are limited to 256 KiB even when chunked. Duplicate keys,
nonstandard JSON constants and excessive nesting fail closed. HTTP planning caps
orders/lots/routes/buckets at 10/20/8/8, permits at most two concurrent calculations,
and returns 429 when saturated. Question ranking accepts five questions and caps
each solve to 0.25 seconds. Standard plan solves cap at two seconds. Limits and the
actual model configuration are reflected in returned planning inputs. This is
single-user loopback software, not a public authenticated service.

## Verification and boundaries

See [verification](phase-2-verification.md), [mathematics](optimization-model.md),
[digital twin](digital-twin.md), [methodology](benchmark-methodology.md) and
[measured results](benchmark-results.md). Dependency/security fixes are documented
in the verification report. No actual customer/financial/time savings, voice
accuracy, ERP integration, Gemini call or external deployment is claimed.

The twin runs static plans and does not replan missed departures. The corpus uses
three customers and minimum questions; all five question kinds and more demanding
routes/lead times receive separate engine tests. Synthetic distributions are
uncalibrated. The application remains local, lacks user/tenant authentication and
cannot execute plans. Phase 3 can build voice orchestration over these proposal
contracts, but eligible free model access, bounded sessions, authenticated consent
design and Phase 4 approval/execution controls still require their own work.
