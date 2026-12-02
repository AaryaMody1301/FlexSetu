# Phase 2 verification — 2 December 2026

## Result and base

**350 passed, 0 failed, 0 skipped**, including **38 real PostgreSQL integration
tests** and 312 other tests. Full required-PostgreSQL execution took 9.97 seconds
in the final local run. This is synthetic development evidence, not production
readiness, actual customer consent or live AI performance.

The workspace initially had no checkout. Cloned the requested repository without
overwriting user files, inspected clean main/remotes/history, fetched origin,
verified PR #1 merged, and verified its successful latest workflow run 46638875427.
Main was `f72fbfffcd2fc21df0a53e73e8c2c44749340ea7`, containing the published Phase 1
head `8005ac2ce494b1b7c99a1c4844b63b2e50b86b47`. Before application edits, reran the
current baseline: **168 passed, 0 failed, 0 skipped** including 30 PostgreSQL tests.
Created `phase-2-optimization-digital-twin` from that verified merged base.

## Environment and actual commands

- Linux x86-64, Python 3.12.14, uv 0.13.9.
- Rootless PostgreSQL 16.2 runtime from pgserver 0.1.4, used solely for isolated
  test/demo databases outside Git. The application role is not superuser and has
  no database/role creation privileges. It owns only synthetic app/test databases.
- Psycopg 3.3.0, Pydantic 2.14.4, OR-Tools 9.15.6755, SimPy 4.1.2.
- FastAPI 0.133.0, locked Starlette 1.3.1, pytest 9.0.3 after security fixes.
- Test database ends `_test`; each PostgreSQL case creates/removes its own UUID
  schema. No production database, SQLite substitution or external inference used.

Executed successfully, using the configured dedicated local test database:

```bash
uv lock --check
uv sync --frozen --extra dev
uv run --frozen --extra dev python -m pytest --require-postgres
uv build
git diff --check
uv run --frozen --extra dev python -m flexsetu demo --budget 3 --seed 0
uv run --frozen --extra dev python -m flexsetu benchmark --count 100 --seed 20261202 --output docs/data
```

The published corpus is intentionally committed JSON/CSV evidence, not a database
dump or runtime cache. Re-run to ignored `artifacts/benchmark` rather than replacing
it. The second 100-scenario run went to scratch storage and matched every
non-latency field. Initial corpus latency was 16.808 seconds; all 700 strategy
runs passed independent validation with no simulated constraint violation.

The rootless PostgreSQL helper ran server and command in one shell, then stopped
the server. Its runtime, data, socket and logs remain outside the repository.
The portable README setup works with native PostgreSQL or a free container engine.
Docker/Compose execution was not available locally; real PostgreSQL was executed
directly. Do not recommend the old test-only binary as a production patch level.

## Coverage and independent checks

| Area | Executed evidence |
|---|---|
| Phase 1 regression | Original import, replay, migration/checksum, immutability, rollback, idempotency, stale version and actual concurrent-lock tests retained |
| Contracts | Strict quantities/timestamps, references, duplicate IDs/keys, horizon, dimensions, numerical bounds, nonfinite metadata and malformed/deep JSON |
| Snapshot | REPEATABLE READ sees pre-commit inventory and holds together while another real session commits a hold; mismatch fails closed; owner-only stock; RECEIVED metadata excluded; no original/consent/audit mutation |
| Solver | Zero/full/short stock, multiple orders/SKUs/warehouses, held lots, uncertainty/cancellation, lead time, route/capacity, substitutions, splits and mandatory infeasibility |
| Mathematical reference | Small exhaustive feasible-allocation enumeration independently confirms all seven objective levels; deterministic repeat solves and seeded randomized invariants |
| Status safety | OPTIMAL/FEASIBLE/INFEASIBLE/UNKNOWN/MODEL_INVALID, injected failures, retained incumbent after later UNKNOWN, invalid output stripped, no extraction without a solution |
| Negotiation | Five question kinds, exact ranking, costs, budgets/customer caps, refusal, duplicates, stale contacted options, repeated recalculation, no useful question and hidden-answer separation |
| SimPy | Actual processes/events, paired supply draws, delay/cancel/uncertain supply, requirement/refusal events, same-time order, deadline/horizon inclusion, arrivals after dispatch, conservation after each event and 25 adverse seeds |
| Fair benchmarks | Same commitments/forecast/disruption hashes, no hidden truth in non-oracle inputs, same-information optimizer, zero-benefit/impossible cases and null latency when no simulation executed |
| API/CLI | Real calculations, request/body/chunking/dimension/concurrency limits, forged-plan rejection, missing references, sanitized errors and no public business mutation routes |

Independent parallel review reran 85 then-current optimizer/negotiation/SimPy tests
and 14 then-current benchmark tests, reviewed the equations and implementation,
and independently confirmed adversarial HTTP fixes. Additional regression cases
were included in the final 350-test run. No remaining blocking issue was reported
in the inspected Phase 2 implementation. This does not claim a formal proof or
exhaustive verification of every possible scenario.

## Genuine application and packaging smoke

Started actual Uvicorn on loopback 8765 and exercised GET health/capabilities/demo/
benchmark summary and POST plan/ranking/simulation/comparison: all returned 200.
Business mutation POSTs returned 404/405. Executed six actual CLI subprocesses:
scenario, hypothetical-demo optimization, seeded simulation, question ranking,
fixture demo and small benchmark; every command exited zero with valid JSON.

A separate real PostgreSQL/Uvicorn smoke on loopback 8766 exercised existing
readiness/orders/inventory/incidents/supply-event reads and the new snapshot→plan→
simulation HTTP chain: all returned 200. Actual migrate/seed/reserve/snapshot CLI
commands succeeded. The synthetic hold left on-hand=60, reserved=60, available=0,
version=2. Original order A remained quantity=40/version=1 and consent count stayed
zero. Planning did not create additional holds or writes.

Built wheel and source distribution. Installed the wheel in a clean environment,
applied lock-derived constraints, ran it from `/tmp` with Python isolated mode,
and verified independently valid hypothetical-demo optimization plus packaged
fixtures, SQL migration and benchmark summary. Source distribution includes
documentation and machine-readable evidence; wheel includes only runtime resources.

## Findings and fixes

1. **Baseline held-stock ordering:** greedy allocation could consume shared stock
   before an order-owned lot and strand restricted stock. Both baselines now use
   owned holds first at equal arrival, then cheaper equal-arrival routes. Regression
   cases prevent artificially weakened baselines.
2. **Previously contacted questions:** validating old plausible outcomes after a
   hypothetical minimum changed could incorrectly reject a later ranking. Inactive
   questions retain syntax/reference/duplicate checks and are excluded before
   contextual relaxation checks. Regression included.
3. **Nonfinite metadata/errors:** NaN/inf/negative elapsed time or invalid NaN JSON
   could generate HTTP 500 during response serialization. Finite numeric contracts,
   bounded error details without raw inputs, and strict calculation JSON rejection
   now return 422. Duplicate/deep JSON and oversized chunked bodies fail closed.
4. **Incorrect test assumption:** a no-flexibility case asserted every strategy
   must tie despite different priority allocation. Corrected it to compare the
   same-information optimizer/elicitation policies; genuine baseline differences
   are retained. Final tests have no failures.
5. **Inherited dependency advisories:** pip-audit initially emitted 12 entries
   covering six unique advisory IDs across pytest 9.0.2 and Starlette 0.50.0.
   Updated pytest to 9.0.3 and FastAPI to compatible version 0.133.0 to
   permit patched Starlette 1.3.1. The final advisory audit covered 32 applicable
   locked packages and reported **no known vulnerabilities**. No suppression used.
6. **CSV whitespace:** the final base-to-head review detected the CSV library's
   default CRLF endings as trailing whitespace. The writer now emits LF on every
   platform, and its report regression checks raw bytes. Committed evidence was
   normalized without changing values. CI fetches two commits and checks the
   actual HEAD-parent diff (the whole PR change on the merge ref); local review
   also checked `git diff --check origin/main..HEAD`.

Free advisory-audit command, after exporting the locked dependency graph:

```bash
uv export --frozen --extra dev --no-emit-project --no-hashes -o artifacts/audit-requirements.txt
uv tool run --from pip-audit pip-audit --no-deps --disable-pip -r artifacts/audit-requirements.txt
```

The actual workspace used explicit scratch cache/output directories because its
home directory is read-only. `--no-deps` audited every exported pinned package;
uv.lock retains installation hashes. Advisory coverage is not a guarantee of
security. A tracked-content credential-pattern scan found no private keys, cloud
API keys or tokens. CI-only synthetic credentials remain explicitly labeled.

## Limits, tooling, cost and publication

Three warnings remain in the final suite: Starlette's httpx compatibility
deprecation, its AnyIO alias deprecation, and an intentional mutated-input
Pydantic serializer warning. No warning was hidden or treated as a failed check.
Windows/macOS, Python 3.11/3.13 and Docker were not executed in this session.
Lock resolution covers supported Python versions, which is not runtime testing.

The cloud-environment runtime skill guided workspace/runtime/package handling.
GitHub connector inspected PR/CI and supports publication; web search and official
PyPI/library documentation verified versions, licenses and compatibility. Parallel
agents implemented/reviewed mathematics, simulation, targeting and integration QA.
Karpathy, Graphify, Context7, PostgreSQL-specific, Diagnosing Bugs, Security Best
Practices and GH Fix CI skills were not available and are not claimed as used.
Development used simple modules, current official references, ordinary pytest and
free pip-audit instead. Additional personal expenditure: **₹0**.

Publication targets the verified main base with a descriptive PR. The workflow now
tests this branch on push and PR using real PostgreSQL, required test execution,
lock/build/whitespace checks and the existing public-repository free-runner guard.
The final PR/report records the exact published commit and its hosted CI result;
local passing checks are not a claim that pending hosted checks have passed.
There is no merge, release or deployment in this phase.
