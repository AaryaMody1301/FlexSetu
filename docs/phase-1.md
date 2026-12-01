# Phase 1: data foundation

Implemented on `phase-1-data-foundation`. See `phase-1-verification.md` for measured
results and `../README.md` for local setup. The checklist below is the accepted scope.

Use the Phase 0 repo and create a focused branch `phase-1-data-foundation`. Read AGENTS.md and contracts first.

1. Add local relational schema and migrations for warehouses, SKUs, inventory snapshots, orders, supply events, incidents and consent/revision/audit records. Choose local PostgreSQL as the transaction target; isolate any SQLite dev adapter and document differences. Seed only reproducible synthetic data, including shortage_001.
2. Validate imports and invariant checks: unique IDs, referential integrity, nonnegative integer quantities, timezone-aware dates, immutable original terms, no duplicate inventory/supply.
3. Add read APIs for incidents, affected orders and versioned snapshots. Add transactional reservation primitives with idempotency, row locking/version checks and rollback tests. Do not expose customer order-changing tools or claim actual voice consent.
4. Include tests for invalid imports, stale versions, duplicate requests, conflict and rollback; concurrent PostgreSQL tests must use an actual local PostgreSQL service or be explicitly recorded as not run.
5. Document seed/start/test instructions and exact results. No external Gemini, paid services, real ERP, cloud deployment, frontend or solver in this phase.

Exit only when tests pass and any unverified integration is clearly marked. Open a PR only after a real remote is available; do not silently merge or claim remote publication.
