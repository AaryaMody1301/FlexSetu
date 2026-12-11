# Recovery transaction and reconciliation model

## Identity, consent and approval

Local principal roles are customer (one customer ID), planner, manager and worker.
Random 256-bit tokens are generated locally; only hashes are stored. Every business
operation authenticates against current DB state, rather than trusting actor labels.
Credential row locks synchronize revocation with an operation. Read-only inspection
uses a consistent read without a lock. This proves local credential possession,
not real customer identity or separate real human operators.

An immutable proposal embeds the full validated RecoveryPlan, snapshot basis,
source mapping, original order revision heads, proposer, expiry and objective
configuration. Its SHA-256 identity excludes only volatile solver elapsed time.
Customer read-back derives exact dispatch/arrival quantities, SKU, warehouse, route,
source, remaining shortage and immutable original quantity/deadline. A random challenge binds
that read-back to the plan/order/revision/customer/credential/hash and expiry.
Only explicit exact acceptance creates a durable consent. Challenge retries are
historical idempotent responses. Versioned consent metadata, revocations and audit
rows are append-only; effective validity is computed from the newest confirmed
version, expiry, revocation, credential state and current revision. Revoking a newer
consent never revives an older one.

The manager approves an exact plan and complete consent map. Roles are separate;
the proposer cannot approve their own principal's plan. A new approval supersedes
the previous pending approval. Arbitrary request labels and demonstration session
confirmations have no authority.

## Local commitment

The planner uses READ ONLY REPEATABLE READ to build a claims-aware snapshot, solves
outside write locks, then checks the basis again under locks before storing it.
Execution lock order is request identity, plan, sorted orders, sorted inventory
resources, then sorted supply rows. Consent confirmation/revocation locks the order;
Phase 1 reservations use the same order/resource ordering. Row reads after lock
waits use READ COMMITTED so a loser sees the winner's committed claims/holds.
No solver or ERP call occurs inside the inventory transaction.

Before any mutation, recompute independent feasibility, original revision heads,
resource versions/content, claim-aware capacity, complete existing-hold coverage,
exact current consents and approver authority. A final **database-clock** point
checks proposal/approval/all consent expiries and dispatch window together. This is
the authorization linearization point; expiry after that accepted local decision
does not retroactively undo it. Revocation after commit is new risk to review.

One PostgreSQL transaction writes all of:

1. New on-hand holds, inventory versions and snapshots; existing holds stay counted once.
2. Confirmed future-supply claims, never available as on-hand units.
3. Append-only order revisions referencing exact consent; original rows remain unchanged.
4. Immutable audit/idempotency result and a durable outbox command.

An injected failure anywhere rolls all of these back. A stale approval returns a
durable `STALE` outcome and audit without any commitment writes. Concurrent exact
retries share one result; changed content/principal under a reused key conflicts.
Distinct plans serialize on shared stock/supply and revalidate, rather than trusting
their earlier optimization. Stable stored lot-to-source IDs prevent SQL insertion
phantoms from remapping a supply claim. New unrelated rows cannot change a claim's
meaning after validation.

## Outbox and self-healing

```mermaid
flowchart LR
  A[Exact consent and approval] --> C[Atomic local commit]
  C --> P[Outbox PENDING]
  P --> S[SENDING with lease]
  S -->|known rejection| R[RETRY with backoff]
  R --> S
  S -->|confirmed acceptance| D[DELIVERED command]
  S -->|timeout or expired lease| U[RECONCILE_REQUIRED]
  U -->|lookup confirms acceptance| D
  U -->|lookup proves absence| R
  U -->|unknown| U
  S -->|permanent rejection or budget used| E[ESCALATED]
```

`DELIVERED` is the **outbox command** status, not delivery of goods. Workflow
`MONITORING` means simulated ERP acceptance established. Actual delivered units
remain zero. A separate durable synthetic inbox is updated using its own connection;
it deliberately demonstrates that local commitment and external acceptance are
not globally atomic. There is no real ERP network connector.

Workers claim one due row with `FOR UPDATE SKIP LOCKED`, commit the lease before
calling the adapter, and fence the result by claim token/lease. No DB locks span
adapter calls. Known rejection retries at most three attempts with exponential
backoff capped at 300 seconds. Expired in-flight claims and unknown errors require
reconciliation, never a blind resend. A remote lookup must prove acceptance or
absence; unknown remains unresolved. Late workers cannot overwrite a newer claim.
The synthetic inbox's unique event ID plus payload hash prevents duplicate effects.

Worker gates and monitoring check committed consent/manager revocation, supply
status/version/arrival/quantity, and inventory/hold conservation. Risks stop pending
sends and escalate while retaining local facts. A risk concurrent with an already
running send cannot unsend it: acceptance remains a separate fact to reconcile.
Precommit monitoring can invalidate and explicitly replan once; new proposals do
not inherit consent or approval. Postcommit automated compensation is intentionally
absent. No permanent stock release is inferred from an ERP timeout.

Database CHECK/FK/immutability guards support application invariants; the database
owner can change or bypass them. Audit is append-only under ordinary DML, not
administrator-proof or cryptographically tamper-evident.
