# Phase 5 preparation — hosted milestone blocked

FlexSetu **0.5.0.dev1** is a development version on
`phase-5-enterprise-integration-preparation`, based on verified merged Phase 4
`07594f1d459f50ee3947cce3e0df492284dfa971`.

The operator explicitly confirmed **no sponsored Enterprise access** and requested
hosted integration remain disabled. Phase 5 is therefore **not complete**. There
is no registered Enterprise agent/app, hosted ADK service, verified Enterprise
identity channel or Enterprise inference. No cloud resources, API enablement,
billing, subscription, release or deployment were created. Additional spend: ₹0.

The local work is concrete preparation: real cryptographic identity checks against
trusted pinned keys, explicit DB role/incident bindings, actual backend read/
calculation tools, actual ADK Agent/Runner/FunctionTool dispatch with a **controlled
local model**, and non-executing registration request metadata. These are distinct
from hosted integration or Gemini reasoning. The full Phase 3 live conversation
acceptance gate remains partial; this phase makes no new inference calls.

## Reproduce local verification

Linux, with the dedicated PostgreSQL test setup from README:

```bash
git checkout phase-5-enterprise-integration-preparation
uv sync --frozen --extra dev --extra live
export FLEXSETU_MODE=offline
export FLEXSETU_TEST_DATABASE_URL=postgresql://flexsetu@127.0.0.1:5432/flexsetu_test
uv run --frozen --extra dev python -m flexsetu enterprise-status
uv run --frozen --extra dev --extra live python -m flexsetu enterprise-demo
uv run --frozen --extra dev --extra live python -m pytest --require-postgres
```

Windows PowerShell uses the same uv commands after:

```powershell
git checkout phase-5-enterprise-integration-preparation
uv sync --frozen --extra dev --extra live
$env:FLEXSETU_MODE = 'offline'
$env:FLEXSETU_TEST_DATABASE_URL = 'postgresql://flexsetu@127.0.0.1:5432/flexsetu_test'
uv run --frozen --extra dev python -m flexsetu enterprise-status
uv run --frozen --extra dev --extra live python -m flexsetu enterprise-demo
```

Windows/macOS/Python 3.11/3.13 are documented but not runtime-verified. The existing
optional `live` extra supplies the compatible ADK/GenAI/auth/cryptography packages;
installing it does not enable inference. No new dependency or cloud deployment SDK
was added. Status and registration artifact preparation work without that extra.

The demo requires a loopback DB ending `_test`, creates a UUID `fs_enterprise_`
schema, imports future-clock-relative synthetic fixtures, provisions local roles
and scope, signs an ephemeral test identity, and runs the five real tools plus
actual ADK dispatch. It verifies original/business/audit records are unchanged by
tool calls, rejects mutation/scope/role injection, revokes the binding and drops
only its owned schema in `finally`. Private signing keys/tokens remain in memory.
The setup's proposal/binding/audit writes are explicit synthetic administrator
actions before the read-only tool comparison, not model-authorized mutations.

## Implemented tools and interfaces

| Tool | Inputs and boundary |
|---|---|
| `incident_summary` | Explicit authorized incident only; original orders and owned holds, not actual delivery |
| `planning_snapshot` | Incident and 1–8 aware buckets; claims-aware consistent DB projection, filtered to scoped resources |
| `solve_recovery` | Same scoped horizon plus bounded hypothetical preferences/fairness; real CP-SAT and independent validation, proposal only |
| `simulate_recovery` | Same-session opaque plan reference and bounded config; actual isolated SimPy execution |
| `recovery_status` | Stored hash must belong to the authorized incident/order set; bounded state/objective/shortage view |

All tool results state `authorized_for_execution=false`,
`enterprise_connected=false`, `external_inference_performed=false`. Original
customer terms, available shared-resource stock and other orders' reserved stock
remain distinct. Other-incident order/hold/source identities are filtered from
model-facing context. No arbitrary caller Scenario, SQL, role, email, user ID or
authentication header can grant authority.

`ToolSession` captures identity outside model inputs/state and rechecks signed
identity, binding, principal and incident scope per call and after expensive work.
Limits: 12 attempted calls, 30-second TTL, 16 KiB input, 128 KiB output, three cached
plans, two simultaneous calculations, at most 10 orders/20 lots/8 routes/8 buckets
per calculation, one-second solver wall budget. Failed requests consume budget.
Close/cancellation invalidates immediately. Corrupted solver output fails closed.
Private plan references cannot move across sessions/incidents. Identity-bound
sessions reject serialization/copying and are **not deployable AdkApp objects**.

The optional ADK lab accepts only its exact controlled ScriptedToolModel class,
never a provider/model string. It constructs actual typed FunctionTools and runs
Runner.run_async, consuming actual SDK FunctionResponses. It uses bounded calls/
events/output/time, random local session IDs, NO_CONTENT telemetry, and deletion/
memory erasure on cleanup. Failed or cancelled cleanup invalidates the capability.
No Gemini/Vertex client, ADC discovery, external model or automatic fallback exists.

## Explicit local CLI

Use `FLEXSETU_DATABASE_URL` for application operations after explicit migration.
Trusted administrator commands (never agent/HTTP tools):

```bash
uv run --frozen --extra dev python -m flexsetu migrate
uv run --frozen --extra dev --extra live python -m flexsetu enterprise-bind binding.json
uv run --frozen --extra dev python -m flexsetu enterprise-revoke-binding BINDING_ID
```

Binding JSON contains `issuer`, `subject`, `audience`, an existing active local
`principal_id` (planner/manager only) and 1–10 explicit `incident_ids`. The subject
is stored as a hash; no identity token or email is persisted. Binding identity and
scope are immutable under ordinary DML; revocation is permanent, with no silent
remapping/reactivation. Database administrators remain trusted and can bypass guards.

Use the normal migration command above for databases created during development.
Readiness requires migration 006. It preserves existing grants and rejects
incident rows outside the original audited allowlist. If an upgrade stops,
review the affected bindings and audit history before proceeding. Do not edit
prior migration checksums or silently authorize new incidents.

For a synthetic local token and trusted public-key configuration outside Git:

```bash
uv run --frozen --extra dev --extra live python -m flexsetu enterprise-tool request.json --verifier-file verifier.json --identity-token-file /tmp/flexsetu-identity.token
uv run --frozen --extra dev --extra live python -m flexsetu enterprise-agent-lab script.json --verifier-file verifier.json --identity-token-file /tmp/flexsetu-identity.token
```

Verifier JSON contains trusted `issuer`, `audience`, `certificates` (key ID to RSA
public PEM) and optional `max_age_seconds`. It is administrator configuration,
never accepted from a model or HTTP request. Token files must be private, owner-only
POSIX regular files; no symlinks/oversize/nonregular files. Windows ACL validation
is not implemented: restrict a private directory manually. No raw token in argv,
URLs, SDK state or ordinary command output. JSON reads reject duplicate fields,
nonfinite numbers, oversized/deep input and unexpected authorizing fields.

`request.json` is `{ "name":"incident_summary", "payload":{"incident_id":"INC-SHORTAGE-001"} }`.
`script.json` is `{ "calls":[{"name":"incident_summary","arguments":{"incident_id":"INC-SHORTAGE-001"}}] }`.
The script supplies fixed synthetic calls, not natural-language inference. Failed
ADK conformance returns a nonzero CLI exit. A successful local run never changes
`phase_complete=false` or the blocked hosted status.

## Registration artifacts and missing hosted evidence

`enterprise-registration-artifact target.json` prints metadata only. A synthetic
target example is in [enterprise-target.json](../fixtures/enterprise-target.json).
Resource syntax is validated; existence, license, quota and IAM are **not** verified.
The artifact has `execution_enabled=false`, no credential/header and no HTTP client.
It must not be presented as registration evidence. No deploy/register command exists.
Setting `FLEXSETU_ENTERPRISE_ENABLED=true` does not enable anything;
`FLEXSETU_MODE=sponsored_enterprise` still fails closed.

Official documentation requires an existing app, Enterprise Admin permissions,
Discovery Engine API, a hosted Agent Runtime resource and sufficient license-based
registration quota. Standard/Plus licenses contribute quota; Frontline contributes
zero. Cross-project IAM may be required. OAuth access passed in `temp:AUTH_ID` and
the Enterprise-provided email are not automatically verified OIDC identity here.
The actual ingress contract must be verified before mapping real users to roles.
Console Model Armor settings do not automatically protect ADK code; application
protection still needs design/review. None was activated in this phase.

Completing Phase 5 additionally requires sponsored hosting/model use with no
personal overage liability, verified identity ingress and scopes, private backend
connectivity (the current DB is loopback-only), a new request-isolated hosted
factory, actual registration and real end-user tool/failure evidence. The local
credential-bearing harness must never be serialized or deployed. No production
identity, public backend, real ERP, real customer delivery or live voice milestone
is claimed. See [identity boundary](enterprise-identity.md),
[verification](phase-5-verification.md) and updated references.
