# Phase 7 · Offline benchmark and failure suite

FlexSetu 0.7.0 adds two local checks. The full PostgreSQL test suite can require
a fixed matrix of safety tests. The new `qualify` CLI runs a paired decision
experiment, deterministic text replay and seven scripted transactions in
disposable schemas. Neither check needs a provider account or key.

Read the [protocol frozen before measurement](phase-7-protocol.md) and
[results and verification](phase-7-verification.md). The [Phase 2 benchmark](benchmark-results.md)
has a different corpus and contact cost. Comparing percentages across the two
studies would confound those changes.

## Reproduce the checks

Start in the repository root on `phase-7-benchmark-failure-suite`. Use Python
3.12, uv 0.13.9, Node.js 22+ and a dedicated empty loopback PostgreSQL 16 test
database. See [local setup](../README.md). The example assumes a local role
`flexsetu` allowed to create schemas in `flexsetu_test`. Keep connection
secrets outside the repository. Use a fresh output path on every run.

Linux

```bash
export FLEXSETU_MODE=offline
export FLEXSETU_TEST_DATABASE_URL=postgresql://flexsetu@127.0.0.1:5432/flexsetu_test
uv lock --check
uv sync --frozen --extra dev --extra live
npm --prefix frontend ci --ignore-scripts --no-audit
npm --prefix frontend run build
mkdir -p artifacts
uv run --frozen --extra dev --extra live python -m pytest --require-postgres --critical-report artifacts/critical.json
uv run --frozen --extra dev --extra live python -m flexsetu qualify --output artifacts/phase7
diff -q docs/data/phase7-critical.json artifacts/critical.json
diff -q docs/data/phase7-runs.csv artifacts/phase7/runs.csv
```

Windows PowerShell

```powershell
$env:FLEXSETU_MODE = "offline"
$env:FLEXSETU_TEST_DATABASE_URL = "postgresql://flexsetu@127.0.0.1:5432/flexsetu_test"
uv lock --check
uv sync --frozen --extra dev --extra live
npm.cmd --prefix frontend ci --ignore-scripts --no-audit
npm.cmd --prefix frontend run build
New-Item -ItemType Directory -Force artifacts | Out-Null
uv run --frozen --extra dev --extra live python -m pytest --require-postgres --critical-report artifacts/critical.json
uv run --frozen --extra dev --extra live python -m flexsetu qualify --output artifacts/phase7
Compare-Object (Get-Content docs/data/phase7-critical.json) (Get-Content artifacts/critical.json) -SyncWindow 0
Compare-Object (Get-Content docs/data/phase7-runs.csv) (Get-Content artifacts/phase7/runs.csv) -SyncWindow 0
```

The optional live dependencies exercise SDK contracts offline. Run each command
only after the previous one succeeds. Never use a shared application database.
Do not run the database demos concurrently with pytest's schema-isolation tests.

## Read the evidence

- The [critical matrix](data/phase7-critical.json) counts separate parameter
  cases. A pass requires successful setup, call and teardown for each.
  Deselection, skips, expected failures, missing parameters or a duplicate
  run fail the gate. The ordinary suite must also pass.
- [Paired results](data/phase7-runs.csv) contain one row per seed and policy.
  Positive reduction means less weighted unmet minimum than the optimizer
  with recorded information. FCFS and priority are validated heuristics.
  Only the five optimization policies involve a CP-SAT optimum.
- The [summary](data/phase7-summary.json) reports variation, latency, paired
  comparisons, priority segments, workflow states and offline agreement.
  Its decision digest covers inputs and all row fields except three timers.
  Compare the digest and CSV across runs. Timing measurements vary.
- Local `trials.jsonl` holds full inputs, contact ledgers, proposed dispatches,
  simulated deliveries and scores. No database credentials or voice audio
  belong in these files. Each case can be regenerated from its seed.
- Exit 1 means a failed qualification check. A missing or mismatched trial
  suppresses aggregate benchmark results. Inspect the failing seeds and
  invariant names or sanitized exception classes. Exit 2 indicates an input,
  configuration or file problem. CLI success alone cannot establish a passing
  pytest safety matrix or the research targets.

## What the checks can establish

Each policy's permitted preferences are reconstructed from recorded inputs and
its own simulated contacts, except the complete-information reference. Check
the independent allocation validator, supply realizations, actual modeled
arrivals and final demand scores. This checker assumes the frozen three-order
design, initial due bucket zero and bucket-zero refusals. It reuses the supply
draw function. It is not a second simulator.

The database scripts exercise synthetic identities and authenticated local
consent, approval and commit. Evidence joins the exact terms, previous revision,
challenge, consent, plan, manager approval and authorization timestamp for each
changed order. The seven cases use one manager as approver and committing actor.
Existing historical audit rows are unchanged. No script establishes actual
customer consent, sends a real ERP update or delivers physical inventory.

Offline replay uses existing known examples. The live conversation gate remains
partial and hosted Enterprise remains disabled. No latency or accuracy claim
for a live voice model follows from this suite.
