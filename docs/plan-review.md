# Plan review — 1 December 2026

## Verdict

The phased plan is technically coherent. Retain PostgreSQL data integrity before
optimization, voice and enterprise deployment. The submitted product is a proposed
system; neither a perfect judging score nor the proposed business improvements have
been demonstrated. Enterprise access remains a dependency for Phase 5, not Phase 1.

Phase 1 is implemented as a local modular application with Psycopg 3 and versioned
SQL migrations. An ORM, message broker, cloud database and extra AI agents are not
needed for these operations. PostgreSQL is the only transaction backend; there is
no SQLite fallback that could hide PostgreSQL concurrency behavior.

## Clarifications applied

1. **Inventory holds preserve commitments.** The trusted local reservation service
   does not revise ordered quantities, original deadlines or customer terms. HTTP
   remains read-only. Customer agreement and manager approval belong to later phases.
2. **No synthetic consent becomes authority.** The pitch's hypothetical negotiated
   minima remain evaluation data. Imported `consents` are empty; the importer has
   no consent field.
3. **Capacity means both stock and order demand.** Sorted order locks protect each
   order's aggregate holds. Sorted inventory locks plus expected versions protect
   on-hand capacity. Incoming 40 units do not count toward today's 60 units.
4. **Retries have content identity.** A key and identical canonical request returns
   the original result; changed actor/items/versions under the same key conflicts.
   Batch item order is irrelevant. No successful transaction leaves a pending key.
5. **Imports are insert-only and atomic.** An exact normalized dataset replay is a
   no-op; changed content or a repeated source event conflicts. Replay never resets
   stock. List order is part of dataset identity, as documented by the importer.
6. **Original data has database guards.** Original orders, revisions, inventory
   snapshots, reservations and audit events reject ordinary UPDATE/DELETE. Their
   database owner can still alter or bypass those guards; they are not tamper-proof.
7. **Tests prove overlap.** Concurrent tests hold a PostgreSQL lock, start separate
   sessions, observe `pg_blocking_pids`, then release it and check final invariants.
   Arithmetic fixtures alone do not test concurrent safety or business impact.

## Boundaries for later phases

- Order `quantity` and `original_due_at` are authoritative. `original_terms` is
  supplemental JSON and must not override those values in future solver prompts.
- Aggregate reservation limits are enforced through the service transaction;
  arbitrary database-owner SQL is outside that boundary.
- Incidents are imported synthetic records. Automatic disruption detection is not
  claimed in this phase. Supply events are metadata; receiving stock is not implemented.
- `/readyz` checks connectivity and the expected migration name. The explicit
  `migrate` command also checks the migration checksum and rejects drift.
- No real ERP, tenancy/authentication, spoken consent, solver, actual delivery,
  externally hosted demo or Gemini Enterprise connection has been implemented.
- Verify eligible free Gemini model access before Phase 3. Verify enterprise
  licenses, permissions and liability for overages before sponsored deployment.
- The next implementation milestone remains Phase 2: deterministic allocation and
  reproducible simulations, using these versioned records and immutable originals.

## Publication workflow

Publish `phase-1-data-foundation` with a reviewable pull request to `main`.
Repository instructions require a PR and prohibit silently merging later phases;
publication does not claim that the changes are already merged.

## Phase 2 implementation review — 2 December 2026

The earlier next-phase notes above describe the Phase 1 review point. Phase 2 now
implements the solver and isolated twin in one application. It needs no analytics
database, external inference, microservice or new hosted resource. Separate
recorded/hypothetical preferences and proposal-only outputs retain the consent
boundary. Independent review checked mathematics, supply/holds, fair information,
event boundaries and API safety; discovered defects and regressions are recorded
in phase-2-verification.md. The observed 16.96% reduction against recorded-only
optimization is below the 20% research target; no result is forced.
