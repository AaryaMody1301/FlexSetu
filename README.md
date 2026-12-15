# FlexSetu

**Voice-driven, consent-aware supply chain recovery.**  
Build with Google Gemini · PS 02: Voice-Driven Agentic Workflow Automation

## Phase 8 · Try FlexSetu locally · v0.8.0

A distributor has 60 bearings for 100 units due today. Can two conversations
keep three customers above their minimums? Run the synthetic incident, compare
modeled arrivals and cancel the truck. The offline walkthrough requires no
credentials, database, microphone or live Gemini calls.

From the checkout with uv and Python 3.12 in the default offline mode

```bash
uv run --frozen python -m flexsetu showcase
```

To serve the interface, use Node.js 22+ and npm. Leave
`FLEXSETU_DATABASE_URL` unset.

```bash
npm --prefix frontend ci --ignore-scripts --no-audit
npm --prefix frontend run build
uv run --frozen python -m flexsetu showcase --serve
```

Open [the workspace](http://127.0.0.1:8765/) and follow the
[two-minute demo](submission/walkthrough.md). The offline conversation lab
accepts typed answers. A scripted confirmation has no authority to approve
orders. Full Gemini Live acceptance remains partial and Enterprise hosting
is disabled. Additional personal spend is ₹0.

[Build the local ZIP](docs/phase-8.md) · [Verification](docs/phase-8-verification.md) ·
[Submission materials](submission/README.md) · [Measured results](docs/phase-7-verification.md)

## Phase 7 · Offline qualification · v0.7.0

[Run the benchmark and failure suite](docs/phase-7.md) with a local test database.
In 140 paired synthetic scenarios FlexSetu reduced weighted unmet minimum
by **12.21%** against the recorded-information optimizer on nonzero baseline
cases. The research target was 20%. Priority-only targeting had lower average
loss than FlexSetu. [Results, individual cases and limitations](docs/phase-7-verification.md)
include escalations, database evidence and offline text replay.
Live conversation acceptance remains partial and hosted Enterprise is disabled.

## Phase 6 · Recovery workspace · v0.6.0

Compare simulated deliveries, change shortage assumptions, inspect the event
timeline and try the customer view. Review stored proposals locally and keep
approval in the authenticated CLI. The app uses synthetic data and stays on
loopback. Enterprise hosting is disabled.

![FlexSetu manager workspace with modeled arrivals for A, B and C](docs/data/phase6-workspace.png)

From the checkout with Node.js 22+, npm and uv, using the default offline mode

```bash
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
uv run --frozen --extra dev python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8765 --ws-max-size 16384 --ws-max-queue 16
```

Open [FlexSetu](http://127.0.0.1:8765/). See the [walkthrough and manager review](docs/phase-6.md)
and [test evidence](docs/phase-6-verification.md). Build frontend assets before
packaging a wheel. Earlier milestones and their limitations follow.

## Phase 5 preparation — v0.5.0.dev1, hosted integration blocked

The operator confirmed no sponsored Gemini Enterprise access. **Phase 5 is not
complete.** Hosted registration, deployment, identity ingress and Enterprise
inference remain disabled. The earlier Gemini Developer API key does not provide
Enterprise app licenses or sponsored Agent Runtime hosting.

Implemented locally: pinned-signature identity checks, explicit incident-to-role
bindings, five bounded read/calculation tools, actual ADK SDK dispatch using a
controlled local model, and non-executing registration artifacts. No model can
create consent, approve, hold stock or execute a plan. No new dependency was added.

```bash
uv sync --frozen --extra dev --extra live
uv run --frozen --extra dev python -m flexsetu enterprise-status
# After configuring a dedicated local FLEXSETU_TEST_DATABASE_URL ending in _test:
uv run --frozen --extra dev --extra live python -m flexsetu enterprise-demo
```

The demo uses an ephemeral synthetic signing key and isolated PostgreSQL schema.
It verifies real backend tools/ADK dispatch, not Google identity or Gemini reasoning.
See [Phase 5 preparation](docs/phase-5.md), [identity boundary](docs/enterprise-identity.md)
and [verification](docs/phase-5-verification.md). No cloud resource was created.

## Phase 4 — v0.4.0 local authorized recovery

Implemented: durable, versioned exact consent under scoped local credentials,
separate manager approval, stock/supply revalidation, atomic local holds/revisions
and outbox, opt-in customer fairness, bounded simulated ERP retries/reconciliation,
and explicit fresh replanning or escalation. Original orders remain immutable.
No public business-write endpoint or model execution tool is added.

```bash
uv sync --frozen --extra dev --extra live
# Configure FLEXSETU_TEST_DATABASE_URL for a dedicated local database ending in _test.
uv run --frozen --extra dev python -m flexsetu workflow-demo
uv run --frozen --extra dev python -m flexsetu workflow-demo --case timeout-after
uv run --frozen --extra dev python -m flexsetu workflow-evaluate
```

These commands create and remove only disposable synthetic test schemas. Scripted
customer actions are labeled; local holds and simulated ERP acceptance do not mean
actual delivery. Phase 3 voice confirmations never become durable consent
automatically. No inference is used in Phase 4; live voice acceptance remains
partial. See [Phase 4](docs/phase-4.md), [transactions](docs/recovery-transactions.md)
and [verification](docs/phase-4-verification.md) for commands, evidence and limits.

## Phase 3 — v0.3.0 voice intelligence

Implemented: a scoped local voice/text interface, real ADK bidirectional Gemini
adapter, deterministic negotiation/read-back/session confirmation, temporary
preference overlays, optimizer recalculation and safe offline replay. The browser
handles PCM capture, playback, interruption and text fallback. Every recovery
preview remains unauthorized for execution.

```bash
uv sync --frozen --extra dev
uv run --frozen --extra dev python -m flexsetu voice-demo
uv run --frozen --extra dev python -m flexsetu voice-demo --refusal
uv run --frozen --extra dev python -m flexsetu voice-evaluate
uv run --frozen --extra dev python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8765 --ws-max-size 16384 --ws-max-queue 16
```

The local interface is `/voice`. No key is needed offline. Genuine English
synthetic-speech probes reached input transcription, typed extraction and native
output audio. Full live completion remains **partially verified** after bounded
guard/timeout outcomes; multilingual model quality remains unmeasured. The 36-case
replay agreement is separate evidence. See [Phase 3](docs/phase-3.md),
[verification](docs/phase-3-verification.md), [voice architecture](docs/voice-architecture.md),
[protocol](docs/negotiation-protocol.md), [evaluation](docs/voice-evaluation.md) and
[optional free setup](docs/free-tier-setup.md). Authenticated local consent/approval/commit now have a separate Phase 4 CLI
boundary. Production identity proofing, real ERP and delivery remain unimplemented.

FlexSetu will discover customer flexibility through multilingual conversations,
turn confirmed terms into constraints, and select a feasible recovery plan before
authorized execution. Phase 2 adds working offline recovery intelligence to the
PostgreSQL data foundation.

## Implemented in Phase 2 — v0.2.0

- CP-SAT allocations with sequential objectives and an independent validator.
- Consistent read-only PostgreSQL planning snapshots, owner-restricted holds,
  multiple SKUs/warehouses, bounded transport and arrival lead times.
- Fair baselines, synthetic negotiation targeting, seeded SimPy digital twin,
  CLI/API calculations and reproducible JSON/CSV evidence.
- Full regression suite and real PostgreSQL verification; see the
  [verification report](docs/phase-2-verification.md) for exact results and limits.

Run the offline demonstration without a database:

```bash
uv sync --frozen --extra dev
uv run --frozen --extra dev python -m flexsetu demo --budget 3 --seed 0
uv run --frozen --extra dev python -m flexsetu optimize --hypothetical-demo
uv run --frozen --extra dev python -m flexsetu simulate --seed 17
uv run --frozen --extra dev python -m flexsetu benchmark --count 100 --seed 20261202 --output artifacts/benchmark
```

Measured corpus result: mean weighted unmet minimum 35.40 versus 42.63 for the
recorded-information optimizer (16.96% reduction; the 20% research target was not
met). Original on-time unit fill is equal across strategies. Priority-only
targeting obtained slightly lower unmet minimum while using more contacts. See
[results and variability](docs/benchmark-results.md). These are synthetic findings.

## Implemented in Phase 1 — v0.1.0

- PostgreSQL schema, versioned SQL migrations and immutable original order terms.
- Strict synthetic-data import with atomic rollback, source deduplication and safe replay.
- Versioned inventory, historical snapshots, incidents, affected orders and audit events.
- Internal stock holds that enforce inventory **and** remaining order quantity,
  reject stale versions and handle concurrent/idempotent requests.
- Read-only FastAPI endpoints and actual PostgreSQL integration tests.

At the Phase 1 checkpoint, consent tables were empty and only internal holds
existed. Phase 4 adds separately authenticated local consent/approval/commit;
synthetic imports still never create consent. Production identity proofing and
Enterprise integration remain unimplemented. Phase 1 sample holds alone do not
authorize split delivery or revise commitments.

## Install

Use Python 3.12 (verified here); the package supports Python 3.11–3.13. Clone the
repository and check out the Phase 8 branch.

```bash
git clone https://github.com/AaryaMody1301/FlexSetu.git
cd FlexSetu
git checkout phase-8-local-release-submission
python -m pip install uv==0.13.9
uv sync --frozen --extra dev
```

`uv.lock` resolves the full application/test dependency graph. A pip-only install
also works with `python -m pip install -e '.[dev]'`, but does not lock transitive
dependencies. Package installation needs internet access; operation and tests
use local PostgreSQL, with no Gemini key or paid service.

## Start a local database

Use PostgreSQL 16 or later installed locally, or the optional Compose configuration
with a compatible container engine. It binds PostgreSQL to `127.0.0.1` and keeps
data in a named volume. The `postgres:16` image tracks maintenance updates.

1. Copy `.env.example` to `.env` and replace `POSTGRES_PASSWORD` with a local password.
2. Start the database and create a separate database for tests:

```bash
docker compose up -d --wait
docker compose exec postgres createdb -U flexsetu flexsetu_test
```

Create the test database once; an "already exists" error on later runs does not
require resetting it. A native PostgreSQL installation works too: create the
`flexsetu` and `flexsetu_test` databases owned by your local development role.
Use a free container engine or native PostgreSQL; no hosted database is required.

### Windows PowerShell environment

```powershell
$env:FLEXSETU_MODE = "offline"
$env:FLEXSETU_DATABASE_URL = "postgresql://flexsetu@127.0.0.1:5432/flexsetu"
$env:FLEXSETU_TEST_DATABASE_URL = "postgresql://flexsetu@127.0.0.1:5432/flexsetu_test"
$env:PGPASSWORD = "your-local-password"
```

### Linux/macOS environment

```bash
export FLEXSETU_MODE=offline
export FLEXSETU_DATABASE_URL=postgresql://flexsetu@127.0.0.1:5432/flexsetu
export FLEXSETU_TEST_DATABASE_URL=postgresql://flexsetu@127.0.0.1:5432/flexsetu_test
export PGPASSWORD='your-local-password'
```

Use a protected PostgreSQL password file (`PGPASSFILE`) to avoid putting a password
in command history. `.env` is read by Compose; the application deliberately reads
process environment variables. Never commit a real password. Database URLs must
name an explicit loopback host; remote/service/query overrides are rejected.

## Migrate, seed and inspect

```bash
uv run --frozen --extra dev python -m flexsetu migrate
uv run --frozen --extra dev python -m flexsetu seed fixtures/phase1_shortage_001.json
uv run --frozen --extra dev python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8765
```

Open [API docs](http://127.0.0.1:8765/docs) or
[inventory](http://127.0.0.1:8765/v1/inventory). Startup does not automatically
create a schema, seed records or reset stock. A repeated migration is a no-op;
modified applied migration files fail checksum verification. Exact dataset replay
is a no-op even after holds; changed content under the same dataset ID conflicts.

| Endpoint | Purpose |
|---|---|
| `GET /healthz` | Process liveness, including without a configured DB |
| `GET /readyz` | DB connectivity and expected migration presence |
| `GET /v1/capabilities` | Honest implementation/integration status |
| `GET /v1/incidents` | Recorded disruption incidents |
| `GET /v1/incidents/{id}` | One incident, or 404 |
| `GET /v1/incidents/{id}/orders` | Affected original orders |
| `GET /v1/orders` | Original order records |
| `GET /v1/inventory` | On-hand, reserved, available and version |
| `GET /v1/inventory/snapshots` | Immutable inventory history |
| `GET /v1/supply-events` | Future/incoming supply, separate from on-hand |

Lists accept `limit` (1–100) and `offset` (0–10,000), with deterministic ordering.
The service is a trusted local single-user development API. Authentication,
tenant isolation and production deployment are later work; keep the loopback bind.

Phase 2 adds GET `/v1/planning/demo` and `/v1/planning/benchmarks`, and validated
POST calculations at `/v1/planning/snapshot`, `/plans`, `/questions`, `/simulations`
and `/compare`. None writes inventory, orders, consent or approvals. Calculation
bodies cap at 256 KiB, with concurrency/solver/scenario limits. See
[request shapes, Linux and Windows commands](docs/phase-2.md).

## Demonstrate an internal stock hold

On a freshly seeded demo, this local CLI command reserves A=20, B=10 and C=30:

```bash
uv run --frozen --extra dev python -m flexsetu reserve fixtures/reservation_001.json
```

It changes available stock from 60 to 0 and inventory version from 1 to 2. Repeating
the identical request returns the original result without another mutation. A new
request must use current versions. These holds preserve all original order terms;
the 40 incoming units stay separate, and no customer consent is manufactured.
There are no public import, reservation, consent or order-update endpoints.

## Test

```bash
uv run --frozen --extra dev --extra live python -m pytest --require-postgres
```

The full command requires the dedicated `_test` database; it fails if the DB is
missing/unavailable. Each PostgreSQL case creates and removes its own UUID schema,
leaving the application database untouched. Tests never drop a supplied database.

For unit tests only: `uv run --frozen --extra dev --extra live python -m pytest -m 'not postgres'`.
Running plain pytest without a test DB explicitly skips PostgreSQL tests; do not
report that as full verification. The CI workflow uses a real PostgreSQL container
and `--require-postgres` on standard public-repository runners, without cache or
artifact uploads. It skips if repository visibility changes to private.

## Documents

- [Phase 2 implementation and commands](docs/phase-2.md)
- [Phase 2 verification](docs/phase-2-verification.md)
- [Optimization mathematics](docs/optimization-model.md)
- [Digital twin](docs/digital-twin.md)
- [Benchmark methodology](docs/benchmark-methodology.md)
- [Benchmark results](docs/benchmark-results.md)
- [Phase 1 verification](docs/phase-1-verification.md)
- [Plan review and decisions](docs/plan-review.md)
- [Requirements and phase gates](docs/requirements.md)
- [Architecture](docs/architecture.md)
- [Domain and tool contracts](docs/contracts.md)
- [Evaluation protocol](docs/evaluation.md)
- [Cost and security](docs/cost-security.md)
- [Phase 1 scope](docs/phase-1.md)
- [References](docs/references.md)

Stop the optional database with `docker compose stop`. Keep the volume if you want
to retain the demo state. No cloud infrastructure, paid AI or actual customer data
is used in Phase 2. Plans are proposals only and unauthorized for execution.
