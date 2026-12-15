# Architecture decisions

## Local-first design

```mermaid
flowchart TD
  ERP[Simulated ERP and inventory events] --> B[FastAPI application]
  UI[React manager interface] --> B
  V[Customer browser voice interface] --> A[ADK voice and workflow agent]
  G[Gemini Enterprise manager agent - sponsored only] --> A
  A <--> L[Gemini Live API - eligible free tier]
  A --> B
  B --> P[Policy, consent and approval service]
  B --> S[OR-Tools optimizer and SimPy simulator]
  P --> DB[(PostgreSQL transactional records)]
  B --> DB
  DB --> O[Transactional outbox and reconciliation]
  DB --> D[DuckDB benchmark and analytics]
  O --> ERP
  O --> B
```

The full diagram is planned architecture. Phase 1 implements FastAPI read APIs,
PostgreSQL records, strict synthetic import, internal inventory holds and audit/
snapshot transactions using Psycopg 3. Approval, outbox, analytics and Enterprise deployment remain later-phase work.
The Phase 3 section below describes the implemented local ADK/voice portions. Optimization/simulation are now
implemented in Phase 2 below. Browser voice
and Enterprise manager interaction will require separate authenticated sessions.
Enterprise registration is distinct from calling the Gemini Developer API.

## Implemented Phase 2 flow

```mermaid
flowchart LR
  DB[(Local PostgreSQL)] -->|READ ONLY REPEATABLE READ| Snapshot[snapshot.py]
  Snapshot --> Contracts[planning.py Scenario]
  Fixtures[Synthetic fixtures] --> Contracts
  Contracts --> Solver[optimizer.py CP-SAT]
  Contracts --> Baselines[strategies.py]
  Contracts --> Questions[negotiation.py what-if solves]
  Solver --> Validator[validation.py independent checks]
  Baselines --> Validator
  Validator --> Twin[simulation.py SimPy]
  Twin --> Reports[benchmark.py JSON and CSV]
  API[FastAPI and CLI] --> Contracts
```

Phase 2 implements the optimization/simulation node of the full planned diagram
above. No Phase 2 calculation writes back to PostgreSQL. Consent, authorization,
approval, inventory receipt, outbox, ERP execution and voice remain unimplemented.
Supporting calculations use standard Python; NumPy/pandas are OR-Tools transitive
requirements, not an additional analytics architecture.

Snapshots divide on-hand into free and order-owned supply lots, retaining all
undelivered demand. Future confirmed supply is separately dated; uncertainty
cannot back guaranteed allocations. Sequential objective proofs, independent
validation and input hashes constrain planning; SimPy checks conservation against
events realized after planning. See optimization-model.md and digital-twin.md.

## Decisions

- Python backend, React/TypeScript web client, single application with modules instead of distributed microservices. ADK orchestrates explicit tools; the model cannot directly execute SQL. Keep service and solver logic independent of the AI transport.
- PostgreSQL is the intended transaction store. Run locally with open-source tooling; use SQLite for early developer-only fixtures only if its concurrency limitations are clearly marked. DuckDB consumes read-only analytical snapshots, never authorizes stock changes.
- OR-Tools CP-SAT uses integer units, time buckets and integer-scaled costs; future transfer and substitution options carry explicit costs and lead times. Distinguish OPTIMAL/FEASIBLE/INFEASIBLE/UNKNOWN/MODEL_INVALID. Only a validated feasible plan may reach approval. UNKNOWN is not infeasibility.
- Optimizer-directed questioning: evaluate plausible constraint relaxations from synthetic or validated preference ranges, estimate marginal reduction in weighted unmet demand, subtract contact cost, and ask the highest-value permitted question. Before confirmation the relaxation is hypothetical, never a commitment. Bound the number of contacts and compare against random and urgency-based selection. When no further question can improve a feasible plan, stop; otherwise escalate as needed.
- Digital twin uses seeded disruption scenarios; compare risk-adjusted cost and service levels rather than claiming an exact prediction. Preserve fixed original commitments in reporting.
- Queue work via a transactional outbox, bounded retries, idempotency keys, and explicit reconcile states. Do not pretend an external ERP update and a local DB transaction are globally atomic. For the simulator, implement an atomic local commit; for future connectors, confirm external state before reporting success.
- No real supplier/caller outreach, no cloud billing, no production data during development. Browser voice is enough for the showcase. Record real integrations separately from fixture replay.

## Implemented Phase 3 transport

Phase 3 implements a local browser voice lab and optional ADK transport. Typed
candidates enter voice_protocol.py for deterministic validation and exact hash-bound
read-back. Explicit browser confirmation changes only an ephemeral Scenario overlay
and invokes existing ranking/optimization/validation. Provider tools have no SQL,
reservation, consent, approval or execution access. voice_api.py owns tokens, Origin,
bounds and cancellation-safe cleanup; voice_provider.py owns streaming; voice_web
owns browser audio. See voice-architecture.md and phase-3-verification.md for the
actual capabilities and live acceptance limitations.

## Implemented Phase 4 local transaction boundary

`authorization.py` authenticates separately provisioned scoped local credentials;
`consent.py` prepares exact stored-plan read-back and append-only consent evidence.
`workflow.py` owns claims-aware proposal snapshots, separate manager approval,
locked stock/supply/revision revalidation and atomic local commitment. New business
operations are explicit local Python/CLI calls; the voice provider cannot invoke
them and no public HTTP business-write endpoint was added.

Local commitment inserts revisions, on-hand holds, future claims, audit and outbox
atomically. `outbox.py` claims one event, releases DB locks, invokes a separately
committing **simulated** ERP and records/reconciles its result. Command acceptance
and actual customer delivery remain separate facts. Stale precommit input can
produce a new proposal; committed risks escalate without automatic compensation.
Optional fairness adds an objective after the weighted-shortage optimum; default
seven-stage behavior remains unchanged. No broker, analytics DB, new dependency
or microservice was added. See recovery-transactions.md and phase-4.md. Earlier
sections record their historical phase boundaries, not the current whole product.

## Phase 5 local preparation and hosted block

The operator has no sponsored Enterprise access. Hosted registration, inference,
identity ingress and deployment stay disabled, and Phase 5 is incomplete.
enterprise_identity.py verifies local pinned identities and explicit incident
bindings; enterprise_tools.py supplies five bounded real read/calculation tools;
enterprise_agent.py exercises actual ADK dispatch using a controlled local model.
enterprise_config.py generates readiness and unexecuted registration metadata;
enterprise_cli.py and enterprise_demo.py expose explicit local preparation.

Identity is captured outside tool schemas/session state. Subject hash bindings
select active planner/manager roles and explicit incident scope, never email/model
claims. Tools read consistent snapshots and independently validate allocations;
there are no consent/approval/commit/reservation/outbox-execution tools. The private
request-bound capability rejects serialization; the local Agent is not an AdkApp
or cloud deployment artifact. No new runtime dependency, service, network backend
or hosting configuration was added. A real hosted factory, trusted ingress and
private backend transport remain future sponsored work; see phase-5.md.

## Phase 6 · Single-process workspace

FastAPI serves a fixed allowlist of compiled React, CSS, font and license assets
from the wheel. The TypeScript client reads the synthetic demo, submits paired
calculations and simulations, checks validation and shared fingerprints, then
publishes both results together. Hash navigation keeps the scenario in memory.
Voice is a separate navigation with explicit start. The file review component
never sends file data to FastAPI. The authenticated local CLI bridges between
PostgreSQL and the review file. See [Phase 6](phase-6.md).

## Phase 7 · Offline qualification

The CLI composes existing planning, simulation, replay and disposable workflow
runners in one process. It independently reconstructs permitted preferences,
checks allocations and arrival accounting, and compares paired decisions twice.
The pytest runner separately checks the critical matrix. CI compares both
compact deterministic artifacts against their published versions. No extra
service, HTTP route or runtime dependency is required. See [Phase 7](phase-7.md).

## Phase 8 · Offline distribution

The [local kit](phase-8.md) packages the existing server, static React bundle,
voice lab and deterministic engines as one Python wheel. The showcase CLI
composes scripted conversations, validates session evidence and replays two
policies under matching assumptions. Optional loopback serving uses the same
FastAPI app with no application database. The release scripts run outside
the service. They never call GitHub release APIs or deploy infrastructure.
