# Phase 1 verification — 1 December 2026

## Result

**168 tests passed; 0 failed; 0 skipped** with PostgreSQL required.
This includes 138 unit/validation/API tests and 30 real PostgreSQL integration cases.
An independent implementation review found no blocking defect in the supported
Phase 1 paths. These results validate the data foundation, not future AI quality,
customer adoption or the proposal's business-impact targets.

## Environment and commands

- Linux x86-64 cloud development workspace; Python **3.12.14**.
- Real PostgreSQL **16.2**, installed rootlessly outside the repository for tests.
- Psycopg **3.3.0**, Pydantic **2.14.4**, FastAPI **0.128.2**, pytest **9.0.2**.
- Application/test dependencies resolved in `uv.lock`; `uv sync --frozen --extra dev` succeeded.
- Database role used for local verification was not a PostgreSQL superuser and
  could not create databases or roles. It owned only the isolated synthetic databases.
- Only loopback networking was used for PostgreSQL and the HTTP service.

Portable test command (after local database setup):

```bash
uv run --frozen --extra dev python -m pytest --require-postgres
```

The cloud execution environment isolates localhost networking between command
sessions. Its scratch-only helper started PostgreSQL and the test command in the
same session, then stopped the server. It supplied separate app/test database URLs
and a protected password file; none of that runtime, its data or credentials is
part of this repository. This setup does not require a paid database service.

## What was verified

| Area | Evidence |
|---|---|
| Migrations | Fresh application, repeat application preserves data, checksum mismatch fails |
| Input validation | Rejects bool/string/fraction/out-of-range quantities, naive/invalid timestamps, bad IDs, duplicate keys and invalid references before DB access |
| Import transactions | Late source-identity conflict rolls back inserted records; exact replay never resets already reserved stock |
| Original records | Direct UPDATE/DELETE of original order/history/audit records rejected by database triggers |
| Balances | Database rejects negative or over-reserved stock; generated availability remains consistent |
| Holds | Checks on-hand availability and each order's remaining unreserved demand |
| Idempotency | Identical retry returns stored result; changed request or actor conflicts; reordered batch is equivalent |
| Versions | Stale order/inventory input fails without leftover request, balance or audit changes |
| Atomicity | Injected audit failure after inventory update rolls back the complete transaction, allowing a clean retry |
| Actual concurrency | Independent PostgreSQL sessions observed waiting on real locks before release; duplicate retry, competing orders and competing holds for one order all preserve invariants |
| Read API | Database-backed results, pagination limits, missing-resource responses and no public write routes |
| Data separation | 60 on hand, 40 incoming, 100 ordered; consent table remains empty |

## Running CLI and HTTP smoke check

Executed the installed package's `migrate`, `seed` and `reserve` commands against
the separate application database. The supplied internal-hold request reserved
A=20, B=10 and C=30; on-hand remained 60, reserved became 60, available became 0,
and the inventory version became 2. The same request returned the exact same
stored result on retry. Re-importing the source dataset left those balances intact.
Original order A remained 40 units and the consent table remained empty.

Started Uvicorn on loopback and made real HTTP requests. `/healthz`, `/readyz`,
incidents, affected orders, inventory, snapshots and supply-event reads returned
HTTP 200. A reservation POST returned HTTP 404. The server was stopped afterward.

## Packaging and publication checks

- `uv build` created both wheel and source distribution.
- Installed the wheel into a separate clean environment and verified the packaged
  SQL migration and API imports; installation does not depend on the source checkout.
- Compose and GitHub workflow YAML parsed successfully; `uv lock --check` passed.
- Credential-pattern scan found no API-token/private-key matches in project files.
  Test credentials in the CI workflow are explicitly ephemeral, not real secrets.
- The GitHub workflow runs the full suite with a PostgreSQL service and a required
  database flag. Its actual hosted status is reported by the pull request checks;
  these local results are not a substitute for that status.

## Limits and remaining work

- The bundled PostgreSQL 16.2 runtime is an isolated test fixture, not a production
  version recommendation. The optional Compose/CI service tracks patched 16.x images.
- Windows, macOS and Python 3.11/3.13 were not executed in this session.
- Docker/Podman itself was not available here; real PostgreSQL was run directly.
  The Compose setup was syntax-checked, not executed locally.
- One dependency deprecation warning appears from Starlette's AnyIO compatibility
  alias. It does not fail any test; no application errors were observed.
- Public authentication/tenant isolation, supply receipt/reconciliation, actual
  customer consent, allocation optimization, voice, approval workflow and Gemini
  Enterprise integration remain later phases.
- No paid resource, external inference call or actual customer/company dataset
  was used. Existing computing hardware/connectivity are outside this accounting.
