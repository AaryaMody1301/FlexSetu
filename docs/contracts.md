# Proposed domain and tool contracts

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
