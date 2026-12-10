# Phase 4 — consent, approval and recoverable local commitment

FlexSetu **v0.4.0**, branch `phase-4-consent-approval-recovery`, is based on merged
Phase 3 commit `444e48ec1ae5da4cff659db603637e98a5620b84`. Phase 3 live completion
remains partial; this phase makes no further inference calls. The new workflow is
an authenticated **local CLI/Python boundary for synthetic data**, not public SSO,
customer identity proofing, a real ERP connector or a production frontend.

Implemented: durable exact consent with versions/revocation, separate manager
approval, stock/supply revalidation, atomic local holds/revisions/outbox, optional
customer fairness, bounded simulated ERP dispatch, reconciliation and explicit
replanning/escalation. No voice/model tool can confirm, approve or execute these
operations. Phase 3 confirmations retain their ephemeral demonstration meaning.

## Reproduce safely

Use the dedicated PostgreSQL setup in README, then on Linux:

```bash
git checkout phase-4-consent-approval-recovery
uv sync --frozen --extra dev --extra live
export FLEXSETU_MODE=offline
export FLEXSETU_TEST_DATABASE_URL=postgresql://flexsetu@127.0.0.1:5432/flexsetu_test
uv run --frozen --extra dev python -m flexsetu workflow-demo
uv run --frozen --extra dev python -m flexsetu workflow-demo --case timeout-after
uv run --frozen --extra dev python -m flexsetu workflow-demo --case replan
uv run --frozen --extra dev python -m flexsetu workflow-evaluate > artifacts-workflow.json
```

Windows PowerShell uses the same uv commands after:

```powershell
git checkout phase-4-consent-approval-recovery
uv sync --frozen --extra dev --extra live
$env:FLEXSETU_MODE = 'offline'
$env:FLEXSETU_TEST_DATABASE_URL = 'postgresql://flexsetu@127.0.0.1:5432/flexsetu_test'
uv run --frozen --extra dev python -m flexsetu workflow-demo
uv run --frozen --extra dev python -m flexsetu workflow-evaluate | Set-Content -Encoding utf8 artifacts-workflow.json
```

Windows commands are documented, not runtime-verified. The demos require a local
database ending in `_test`, create a UUID `fs_demo_` schema, and drop only that
schema in `finally`. They never migrate/seed application `public` records. Original
fixture quantities are preserved; dates are shifted into a future DB-clock-relative
horizon **before import**. Subsequent originals remain unchanged. Scripted customer
actions are explicitly synthetic, never evidence of actual customer consent.

Seven cases cover normal acceptance, revocation/cancellation before commit,
timeout after remote acceptance, permanent rejection, transient retry and fresh
replanning. Actual delivery is always zero: the demo executes holds and simulated
command acceptance, not dispatch or delivery. See [measured results](data/phase4-workflows.json).

## Explicit local operations

Application operations need `FLEXSETU_DATABASE_URL`, explicit migrations, seeded
synthetic records and separately provisioned credentials. Provisioning/revocation
are trusted local-administrator commands, requiring the administrator's DB access:

```bash
uv run --frozen --extra dev python -m flexsetu migrate
uv run --frozen --extra dev python -m flexsetu workflow-principal planner planner --token-file /tmp/flexsetu-planner.token
uv run --frozen --extra dev python -m flexsetu workflow-principal manager manager --token-file /tmp/flexsetu-manager.token
uv run --frozen --extra dev python -m flexsetu workflow-principal alice customer --customer-id CUSTOMER-A --token-file /tmp/flexsetu-alice.token
uv run --frozen --extra dev python -m flexsetu workflow-principal worker worker --token-file /tmp/flexsetu-worker.token
uv run --frozen --extra dev python -m flexsetu workflow-propose proposal.json --credential-file /tmp/flexsetu-planner.token
```

Use a private directory outside Git in place of `/tmp` on Windows and restrict its
ACL manually; Windows ACL validation is not implemented/tested. POSIX files are
created exclusively with mode 0600; reads reject symlinks, non-regular files, wrong
owner or group/world access. Raw credentials never travel in command arguments or
ordinary JSON output. They are generated once, stored as SHA-256 hashes in DB,
and read from the private file on each command. Do not commit credential files.

`proposal.json` contains a future, aware `snapshot` horizon, optional hypothetical
preferences, `fairness` (`none` or `minimax_customer_shortfall`) and `ttl_seconds`
(30–86400, default 3600). Example shape, with dates replaced by a future horizon:

```json
{"snapshot":{"incident_id":"INC-SHORTAGE-001","buckets":["2027-01-01T18:00:00Z","2027-01-02T18:00:00Z"]},"hypothetical":{"A":{"minimum":20},"B":{"minimum":10},"C":{"minimum":30}},"fairness":"minimax_customer_shortfall"}
```

The fixture's historical supply/order dates are not automatically shifted by real
application commands. Use the isolated demo for the illustrative 60% calculation.

| Command suffix after `workflow-` | Input and required role |
|---|---|
| `consent-prepare input.json` | `{plan_hash,order_id,expires_at}`, scoped customer |
| `consent-confirm input.json` | `{challenge_id,terms_hash,accepted:true}`, same customer credential |
| `consent-revoke input.json` | `{consent_id}`, same order's customer |
| `approve input.json` | `{plan_hash,consents:{order_id:consent_id},idempotency_key,ttl_seconds?}`, manager |
| `commit input.json` | `{approval_id,idempotency_key}`, manager |
| `inspect PLAN_HASH` | Planner/manager/worker; bounded audit and immutable plan |
| `monitor PLAN_HASH` | Planner/worker; detect stale evidence or committed risk |
| `replan PLAN_HASH` | Planner; one fresh proposal after stale detection |
| `dispatch` | Worker; one local simulated ERP attempt, optional `--simulate timeout_after` etc. |
| `reconcile EVENT_ID` | Worker; query durable simulated inbox before retrying uncertainty |

Every command in the table also requires `--credential-file PATH`. The exact JSON
read-back returned by `consent-prepare` must be reviewed and explicitly accepted.
No arbitrary actor field, Phase 3 session ID, hypothetical answer, silence or model
output substitutes for that separate authenticated action.

All affected orders need exact consent, including unchanged commitments and
explicit unfulfilled quantities. The manager approves the exact hash and consent
map; default approval TTL is 600 seconds (maximum 3600). Pending approval is
invalidated by customer/approver credential revocation, consent revocation,
supersession, expiry, revision drift, stock/supply drift or elapsed dispatch window.
An identical idempotent retry returns historical results, not new authority.

## Boundaries and remaining work

- FastAPI remains local/read-and-calculation oriented; no new HTTP business-write
  endpoints or model mutation tools. Capabilities distinguish the authenticated
  local workflow from the voice demonstration.
- Execution supports original SKU and local warehouse routes. General transfers
  and substitutions remain Phase 2 modeled proposals, not executable operations.
- Existing holds must be represented in full and remain owner-bound; they are not
  delivered units. Future claims reduce availability for subsequent executable
  proposals and cannot be treated as today's stock.
- Legacy `/v1/planning/snapshot` retains its Phase 2 proposal-only projection. It
  does not include the Phase 4 future-claim ledger; use `workflow-propose` for the
  claims-aware executable workflow. Neither endpoint alone authorizes execution.
- Before commit, stale evidence can produce a fresh proposal requiring fresh
  consent and approval. After commit, monitoring/worker gates escalate new risks,
  preserve facts/holds and reconcile. There is no automatic compensation,
  inventory receipt, hold release, actual delivery or second executable recovery
  for already committed orders. These require a reviewed extension to the ledger.
- No real identity proofing, tenant isolation, production ERP, Enterprise access,
  hosted deployment or React production UI is claimed. The next planned phase is
  sponsored Enterprise integration, which requires separately verified access.

See [transaction model](recovery-transactions.md), [fairness](optimization-model.md)
and [verification](phase-4-verification.md). Additional expenditure: **₹0**. No new
dependency, paid resource, external inference, release or deployment was introduced.
