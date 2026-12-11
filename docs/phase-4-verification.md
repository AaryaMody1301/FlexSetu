# Phase 4 verification — 10 December 2026

## Status and verified base

FlexSetu **v0.4.0** implements the local consent/approval/recovery phase. The
workflow is a synthetic, locally credential-authenticated backend, not production
identity proofing or a real ERP integration. Phase 3's full live conversation
acceptance remains partial. Phase 4 made **zero external inference calls**.

Before changes: working tree clean on main, remotes inspected, origin fetched,
PR #3 confirmed merged at `444e48ec1ae5da4cff659db603637e98a5620b84`, and exact-head
main workflow [48018154524](https://github.com/AaryaMody1301/FlexSetu/actions/runs/48018154524)
confirmed successful. Created `phase-4-consent-approval-recovery` from that commit.
The current baseline was rerun: **508 passed, 0 failed, 0 skipped**, including
**39 real PostgreSQL cases**, with three disclosed warnings in 42.12 seconds.
No existing edits were overwritten. Published Phase 2 benchmark JSON/CSV/summary
and Phase 3 genuine live evidence remain unchanged.

## Final automated verification

**644 passed, 0 failed, 0 skipped**, including **138 real PostgreSQL cases**;
79.89 seconds. There are 136 additional tests. Final collection independently
counted 644 total/138 postgres-marked cases. The existing three warnings remain:
Starlette/httpx deprecation, AnyIO portal alias deprecation, and an intentional
Pydantic serializer warning in the mutated-model regression. None was suppressed.

The environment is Linux x86-64, Python 3.12.14, uv 0.13.9 and isolated rootless
PostgreSQL 16.2 on loopback. This is a test runtime, not a production patch-level
recommendation. Each PostgreSQL test owns a unique disposable schema in the
dedicated `flexsetu_test` database; the application role is not superuser.
There is no SQLite substitute. Optional ADK/GenAI pins remain 2.15.1/2.34.0; no
application dependency changed, and uv.lock differs only in project version.

Executed (database URLs set to the dedicated test runtime):

```bash
uv lock --check
uv sync --frozen --extra dev --extra live
uv run --frozen --extra dev --extra live python -m pytest --require-postgres --junitxml=/tmp/phase4-pytest.xml
node tests/browser/audio-unit.mjs
FLEXSETU_PLAYWRIGHT_MODULE=/workspace/work/browser-tools/node_modules/playwright/index.mjs FLEXSETU_TEST_PYTHON=.venv/bin/python node tests/browser/voice-browser.mjs
uv run --frozen --extra dev python -m flexsetu workflow-evaluate
uv run --frozen --extra dev python -m flexsetu optimize fixtures/phase4_fairness_001.json
uv run --frozen --extra dev python -m flexsetu optimize fixtures/phase4_fairness_001_enabled.json
uv build
python -m compileall -q src
git diff --check origin/main
```

`UV_CACHE_DIR` points to writable workspace scratch on this Cloud environment.
The same uv/test commands apply in PowerShell after the environment assignments
in phase-4.md and README. Windows/macOS and Python 3.11/3.13 were not executed.

The existing browser suite passed **16 actual Chromium/Playwright checks** and
the separate PCM/DSP suite passed **16 checks** after the Phase 4 integration.
It starts real Uvicorn and exercises synthetic microphone/AudioWorklet capture,
backpressure, cleanup, safe rendering, mobile layout and the real A→B backend
confirmation flow. Controlled provider events remain labeled; no Gemini call or
new real voice measurement occurred.

Wheel and source archives built successfully. The installed **base-only** wheel
was exercised from `/tmp` with Python `-I`: version 0.4.0, no optional Google SDK,
valid offline OPTIMAL plan, voice demo/status and all four SQL migrations plus
static assets/fixtures present. A real Uvicorn process using that installed wheel
and a unique PostgreSQL smoke schema returned healthy/ready phase 4, read orders
and `/voice`, exposed the CLI-only capability and rejected all six tested business
write paths with 404/405. Originals, stock and consents remained unchanged; the
owned smoke schema was removed. These smoke operations made no inference call.

## Transaction and security coverage

| Boundary | Actual verification |
|---|---|
| Identity | Scoped role/customer possession, invalid/Unicode/revoked tokens, private credential file creation/reads, no token in ordinary output, owner/mode/symlink/FIFO checks |
| Consent | Exact read-back, explicit strict acceptance, versions, duplicate replay, supersession, revocation, expiry/equality, stale revision, wrong customer/hash/plan/state and append-only evidence |
| Approval | Complete exact consent map, separate manager, current approval identity, manager revocation/expiry and changed idempotency payload |
| Commit | Current stock/supply/basis, existing holds counted once, original orders unchanged, atomic revisions/holds/claims/outbox/audit, injected late failure rollback |
| Concurrency | Real observed PostgreSQL lock waits for competing stock/future claims, duplicate concurrent requests/capture, distinct recoveries cannot oversubscribe |
| Source identity | Concurrent supply insertion after validation cannot remap a future claim to a different source |
| Expiry | First consent or manager approval expiring during later validation fails the final shared DB-clock gate |
| Outbox | SKIP LOCKED, bounded retries/backoff, crash/lease expiry, stale claim fencing, no DB locks during send, ambiguous before/after acceptance, real synthetic lookup, remote deduplication |
| Postcommit risk | Consent/manager authority changes, cancelled/delayed/reduced supply even without version bump, inventory/hold corruption, no automatic compensation; in-flight acceptance remains a separate fact |
| Surface | No new HTTP business writes, no voice/model confirmation/approval/execution tool, strict bounded CLI JSON and safe exception messages |

Independent agents implemented/reviewed consent, outbox and fairness, then inspected
security/concurrency and CLI integration. The final independent review reported
no remaining blocker in inspected local code. Review does not imply production
SSO, universal constraint safety or genuine live completion.

Defects found and fixed with regressions:

- Positional supply remapping after an INSERT phantom: persist exact lot-to-source
  IDs from the original consistent read and use them during claims.
- Expiry during sequential evidence validation: recheck all expiries and dispatch
  window at one final DB-clock point immediately before mutation.
- Postcommit metadata-only checks: recompute actual supply quantity/arrival/resource
  and inventory/hold conservation, rather than trust version numbers alone.
- Approver revocation: recheck the approving manager's current credential and
  monitor later revocation as risk, even if another authorized manager commits.
- Unbounded/nonregular CLI input: bounded regular-file descriptor reads reject
  FIFOs and changing/oversized content; credential reads reject unsafe permissions.

A fresh free pip-audit 2.9.0 check of **63 applicable locked packages** found **zero
known vulnerabilities**, without suppression. Export used the frozen dev/live
graph; the fully pinned transitive graph was audited with `--no-deps --disable-pip`.
The audit cache was redirected into the writable workspace after the initial
default cache path was read-only. Credential-pattern scanning found no API keys,
private keys or generated Phase 4 credentials in tracked/new source files.
No raw speech, recordings, DB dumps, credentials or cache directories are committed.

## Actual workflow and fairness measurements

[Seven-case report](data/phase4-workflows.json): **7/7 expected outcomes, 0 failed**,
3.3153 seconds total; observed mean case latency 0.4735 seconds, population standard
deviation 0.3775 seconds, n=7. This is one small scripted run, not a calibrated
production success rate or statistically supported latency claim.

| Case | Final recovery outcome | Simulated command acceptances |
|---|---|---:|
| Normal | MONITORING | 1 |
| Customer revocation before commit | STALE; no holds/revisions/outbox | 0 |
| Cancelled supply before commit | STALE; no holds/revisions/outbox | 0 |
| Timeout after acceptance | Reconciliation establishes MONITORING; one send | 1 |
| Permanent ERP rejection | ESCALATED; local facts/holds retained | 0 |
| Transient rejection | MONITORING after second bounded attempt and real backoff | 1 |
| Replan after cancellation | Old STALE; new AWAITING_APPROVAL, 40 units unfulfilled, no inherited consent | 0 |

All cases preserved originals and recorded zero constraint violations in tested
invariants. The initial modeled allocation is A20/B10/C30, 3/3 modeled minima and
60% original on-time unit fill. Successful local commitments hold 60 on-hand units
and claim 40 future units. **Actual delivered units remain zero.** Scripted customer
actions are labeled, and no real customer consent/adoption or financial saving is
inferred. Temporary schema cleanup is established on success/failure. Quantities,
scripts and invariants reproduce; IDs, DB snapshots, clock-relative dates and
runtime naturally differ.

[Paired fairness example](data/phase4-fairness.json): both default and opt-in policies
are independently validated OPTIMAL with weighted minimum shortfall 4. Worst
customer shortfall changes **10000→5000 basis points**, original shortfall and
unfulfilled demand stay 4, and final tie-break objective worsens **6→8**. Twenty-five
seeded tiny exhaustive cases independently verify every optional objective; default
seven-stage serialization/fingerprints and legacy benchmark evidence are retained.
This is a synthetic distributional tradeoff, not a measured business improvement.

## Limits, expenditure and publication

The scope is one local backend with credential-possession authentication. Execution
uses original SKU/local warehouse routes; Phase 2 transfer/substitution proposals
cannot execute. Fresh executable proposals subtract durable future claims. Legacy
Phase 2 snapshots remain proposal-only and do not expose that new claim ledger.
Already committed orders require operator reconciliation before another executable
recovery; automated compensation, hold release, inventory receipt and actual
delivery are absent. A risk concurrent with an in-flight external effect cannot be
made globally atomic. Windows ACL validation and production identity/tenancy are
unimplemented, and the DB owner can alter guards. Full live acceptance remains
partial. Enterprise registration/deployment requires separately confirmed sponsored
access and is not claimed.

Used: Cloud Runtime skill, GitHub plugin, official PostgreSQL/Python references,
parallel implementation/review agents, pytest, actual PostgreSQL, OR-Tools,
Playwright/Chromium and free pip-audit. No unavailable specialized skill is claimed.
Additional personal expenditure: **₹0**. No paid service, billing activation,
external inference, release or deployment. Publication uses a reviewable PR to
verified main; no automatic merge. The PR/final report records the exact remote
commit and hosted checks rather than treating local results as publication proof.
