# FlexSetu

**Voice-driven, consent-aware supply chain recovery.**  
Build with Google Gemini · PS 02: Voice-Driven Agentic Workflow Automation

FlexSetu will discover customer flexibility through multilingual conversations,
turn confirmed terms into constraints, and select a feasible recovery plan before
authorized execution. Phase 1 establishes the data and transaction foundation.

## Implemented in Phase 1 — v0.1.0

- PostgreSQL schema, versioned SQL migrations and immutable original order terms.
- Strict synthetic-data import with atomic rollback, source deduplication and safe replay.
- Versioned inventory, historical snapshots, incidents, affected orders and audit events.
- Internal stock holds that enforce inventory **and** remaining order quantity,
  reject stale versions and handle concurrent/idempotent requests.
- Read-only FastAPI endpoints and actual PostgreSQL integration tests.

**The voice agent, solver, customer consent capture and Gemini Enterprise integration
belong to later phases.** Consent tables are empty. The sample holds are internal
reservations; they do not authorize split delivery or revise customer commitments.

## Install

Use Python 3.12 (verified here); the package supports Python 3.11–3.13. Clone the
repository and check out the Phase 1 branch until its pull request is merged:

```bash
git clone https://github.com/AaryaMody1301/FlexSetu.git
cd FlexSetu
git checkout phase-1-data-foundation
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
uv run --frozen --extra dev python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8000
```

Open [API docs](http://127.0.0.1:8000/docs) or
[inventory](http://127.0.0.1:8000/v1/inventory). Startup does not automatically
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
uv run --frozen --extra dev python -m pytest --require-postgres
```

The full command requires the dedicated `_test` database; it fails if the DB is
missing/unavailable. Each PostgreSQL case creates and removes its own UUID schema,
leaving the application database untouched. Tests never drop a supplied database.

For unit tests only: `uv run --frozen --extra dev python -m pytest -m 'not postgres'`.
Running plain pytest without a test DB explicitly skips PostgreSQL tests; do not
report that as full verification. The CI workflow uses a real PostgreSQL container
and `--require-postgres` on standard public-repository runners, without cache or
artifact uploads. It skips if repository visibility changes to private.

## Documents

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
is used in Phase 1.
