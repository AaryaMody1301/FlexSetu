# Proposed domain and tool contracts

## Implemented Phase 2 contracts

`planning.py` defines frozen, extra-field-forbidding Scenario, PlanningOrder,
Preference, SupplyLot, Route, ModelConfig, Allocation, SolverStage/Outcome,
Validation and RecoveryPlan contracts. Quantities reject booleans, strings,
fractions and negatives; timestamps require explicit timezones. Dimensions,
horizon, candidate work and objective arithmetic are bounded.

Original order fields are immutable inputs. `recorded` preferences are existing
information; `Scenario.hypothetical` contains temporary modeling changes. Public
candidate catalogues specify supported warehouse/SKU questions without hidden
answers. Actual authenticated consent has no Phase 2 creation operation. No
preference can authorize execution. Allocations distinguish departure and arrival
and propose revised delivery quantities without changing original records.

Every plan embeds its Scenario, snapshot/source versions and canonical hash,
allocations, explicit unfulfilled quantities, solver status/version/stage
objectives/bounds/latency, independent validation, reasons, assumptions and risks.
`authorized_for_execution` is always false. Non-solutions have no allocations;
invalid outputs fail closed. Elapsed times and bounds must be finite. Validation
errors omit raw inputs.

`snapshot.SnapshotRequest` supplies an aware horizon and optional incident.
`negotiation.Question` uses integer-weight synthetic outcomes, never calibrated
probabilities. Simulated responses update only the hypothetical map. SimPy config
bounds seeded disruptions, requirement changes, refusals and overrides; results
record arrival-only delivery metrics and conservation. See phase-2.md for actual
HTTP request shapes and limits. The tool surface below includes future tools,
which remain unimplemented unless explicitly listed in phase-2.md.

## Records

- `Order`: id, customer_id, sku, warehouse_id, quantity, original_due_at, original_terms, version. Keep original terms immutable. Revision records track current agreed terms, not replacements of history.
- `InventorySnapshot`: sku, warehouse_id, on_hand, reserved, available_to_promise, version, observed_at. Store integer units; prevent negative balances and double counting of replenishment.
- `SupplyEvent`: id, sku, warehouse_id, arrival_at, quantity, status, source, version. Only eligible supply available by a bucket can support allocations; uncertain receipts stay explicitly conditional.
- `Incident`: id, affected_order_ids, source_event_id, status, created_at, version.
- `Consent`: id, authenticated customer actor, order id/version, exact terms (quantities, deadlines, alternatives), captured_at, expires_at, revoked_at, confirmation evidence reference, state. Historical preferences are distinct from active consent. Explicit read-back and authenticated acceptance required; no consent inferred from silence, interruption, ambiguous speech or replay.
- `RecoveryPlan`: id, input snapshot versions, allocations per time bucket, constraint/objective version, solver status, cost/risk, consent references, revision hash, status.
- `Approval`: id, authorized manager actor, plan hash, timestamp, expiry. Approval is scoped to an exact proposal.
- `AuditEvent`: id, timestamp, actor, incident_id, event_type, previous/new state, request/idempotency reference. Append-only at application level; do not claim cryptographic tamper proofing unless implemented and tested.

## Planned tool surface

| Tool | Boundary |
|---|---|
| `get_incident` / `get_snapshot` | Read only; scope to authorized role/customer. |
| `rank_questions` | Hypothetical optimizer what-if; no change to orders. |
| `propose_terms` | Produces exact bounded proposal; no approval authority. |
| `capture_confirmed_consent` | Requires authenticated customer context and explicit confirmation; validates exact terms. |
| `solve_recovery` / `simulate_plan` | Pure proposal based on versioned inputs. |
| `request_manager_approval` | Creates pending review; cannot self-approve. |
| `commit_approved_plan` | Only backend authorized execution; verifies actor, consent, approved hash, expiry, inventory versions and capacity under transaction lock; idempotent. |
| `reconcile` | Reports verified external/local status; uncertain outcomes remain unresolved. |

Actual Phase 1 HTTP APIs: liveness/readiness/capabilities plus read-only incidents,
affected orders, orders, current inventory, inventory snapshots and supply events.
Internal `import_dataset` and `reserve_stock` are trusted local operations; they do
not capture customer consent, approve plans or revise commitments. See README for
paths. Future agent mutation tools are not implemented.

The original order row remains version 1 and is immutable. Future negotiated
versions use separate revision records. Each Phase 1 reservation batch increments
each touched inventory version once; holds do not modify an order's terms/version.

## State and invariants

`DETECTED -> ANALYZING -> NEGOTIATING -> PROPOSED -> AWAITING_APPROVAL -> APPROVED -> COMMITTING -> COMMITTED -> MONITORING -> CLOSED`.

Any stale inputs or revoked consent before commit invalidates the plan and approval. Any ambiguous external commit outcome becomes `RECONCILE_REQUIRED`, not a blind retry. A new incident after commit triggers a new recovery revision. Infeasible or policy-disallowed actions become `ESCALATED`. Declined proposals keep existing terms; a missed original commitment is recorded honestly. Revisions need fresh consent and manager approval when terms change materially.

Invariant examples: nonnegative integer quantities; cumulative allocated supply <= eligible inventory and arrivals by each bucket; no allocation > order remaining; no unauthorized revision; all committed changes reference valid consent and approval; conflicting commits cannot both reserve the same stock. Inventory, delivery lead time and transport capacity must be validated for the promise, not merely aggregate supply.

## Implemented Phase 3 contracts

CandidateAnswer binds session/customer/order/question/integer turn and strict
kind/value, with complete/ambiguous/conditional/refused flags. Optional deadlines
must equal explicit aware buckets. Observed values are never snapped to synthetic
outcome distributions. NormalizedTerms, Readback, ConfirmationRequest and
SessionConfirmation bind source/hash/version, quantities, dates, split arrangement
and supported alternatives. None grants production consent or execution authority.

Tools are get_context, next_question, submit_candidate, request_clarification,
prepare_readback, confirmation_status and recovery_preview. No tool acknowledges
or confirms. Browser controls acknowledge exact read-back and submit its current
hash/version/turn; stale, duplicate, cross-scope and interrupted confirmations fail.
State and validated overlays are process-local. No raw transcript/audio persistence
is enabled. See negotiation-protocol.md and phase-3.md for transitions and wire shapes.

## Implemented Phase 4 authority contracts

ProposalRequest binds SnapshotRequest, bounded hypothetical preferences, optional
fairness and a 30–86400 second TTL. Only the planner credential can create a stored
proposal. Independent feasibility, exact immutable payload identity, current order
revision heads, future source IDs and a claims-aware snapshot basis are recorded.
Solver plans themselves still always have authorized_for_execution=false.

A consent challenge derives exact per-order dispatch/arrival/SKU/warehouse/source/
quantity and explicit unfulfilled units from that proposal. Customer credential,
plan hash, base revision, terms hash, challenge and expiry bind explicit acceptance.
Existing consents store immutable confirmed evidence; consent_metadata supplies
monotonic versions and plan links, and consent_revocations records revocation.
Stored state is historical: effective authority is recomputed, including newest
version, expiry, revocation, principal state, current revision and exact scope.
Phase 3 SessionConfirmation and hypothetical preferences are never accepted here.

ApprovalRequest binds the exact plan hash, complete order-to-consent map, expiry
and idempotency key. Manager identity comes from authentication, not JSON. Only the
current approval can commit. CommitRequest contains approval_id/idempotency_key;
all evidence and resources are checked under locks and one final DB-clock expiry
point before mutation. A stale commit returns committed=false/state=STALE; no
partial hold/revision/outbox is written. A successful local result records held
units, claimed future units, zero delivered units and ERP acceptance=false.

Workflow runs are projections; original orders, revisions, consent evidence,
revocations, approvals, request results, supply claims and audits have ordinary-DML
immutability guards. Outbox states distinguish pending, known retry, command
acceptance, uncertain outcome and terminal failure. Monitoring may invalidate or
escalate; replanning never inherits authorization. See recovery-transactions.md.

## Phase 5 local identity and tool contracts

PinnedOidcVerifier accepts a trusted configured HTTPS issuer, one audience and
bounded public RSA keys. It verifies strict RS256 JWT signatures/claims/time; no
network discovery, unsigned decode, email or model role establishes authority.
resolve_identity rechecks the explicit binding, active principal and incident in
PostgreSQL. Only planner/manager local roles are supported. Bind/revoke are trusted
administrator CLI operations; bindings/scopes are immutable and revocation is
permanent. No silent remap, real Google identity or hosted SSO is claimed.

ToolSession schemas accept incident/horizon/hypothetical calculation fields or a
same-session plan reference/hash. Exactly incident_summary, planning_snapshot,
solve_recovery, simulate_recovery and recovery_status are allowed. The credential
is private server state; request roles/user IDs/certificates cannot grant access.
Every result is bounded, incident-filtered and unauthorized for execution. Tools
never write business/audit rows and recheck current identity before returning.

The ADK conformance harness accepts fixed ScriptedCall(name,arguments) records,
not a cloud model string or arbitrary provider. Actual SDK function dispatch is
verified with controlled responses, bounded session state and cleanup. No actual
inference or Enterprise connection is implied. RegistrationTarget validates public
resource syntax only; output artifacts always have execution_enabled=false and
resource_access_verified=false. No registration/deployment operation exists.

## Phase 6 · Review handoff

The CLI exports a JSON object with packet and seal. The flexsetu-review-v1 packet
contains the immutable workflow plan hash, exact terms and consent ID per order,
earliest consent/plan/dispatch deadline and random idempotency key. The browser
returns the same object with reviewed=true. This flag only records intent to
submit for review. The CLI requires the expected hash from a separate input, the
same manager credential, a matching HMAC-SHA256 seal over the canonical packet
and the existing Phase 4 approval checks. The CLI invocation expresses approval.
Review files are neither credentials nor executable plans. There is no HTTP
upload or approval operation. Customer demo preferences remain hypothetical.

## Phase 7 · Qualification evidence

`qualify` accepts a new output directory and requires offline mode and an
explicit local test database. Read [the report schema and exit codes](phase-7.md).
In paired comparisons, `evaluation_truth` is the initial synthetic label set.
The last in-horizon requirement change for an order supersedes its scoring
label in event order. The solver never receives those future changes.

New `RECOVERY_COMMITTED` audit payloads include the exact approval ID and the
database-clock timestamp `authorization_checked_at` used for the final
pre-write expiry check. Idempotent responses retain their previous shape.
No backfill, new role or permission is involved.

## Phase 8 · Offline showcase

`showcase --json` emits one deterministic synthetic incident record. The
`fcfs`, `proposal` and `truck_cancelled` objects report first-bucket arrivals,
minimums met, original fill, remaining unfilled units, outcome and solver
status. Cancellation reuses the proposal. `refusal` describes a separate
session. `authenticated_consent` and `authorized_for_execution` are false.
A failed check prevents the report. `--serve` and `--json` are mutually exclusive.
