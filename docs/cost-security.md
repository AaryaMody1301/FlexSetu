# Cost and security rules

## Strict zero personal spend

- Phases 0–2 are offline-only for inference. Phase 1 permits a loopback PostgreSQL connection and never initializes an external AI provider. Do not enable billing, enter payment details, add paid subscriptions, or deploy infrastructure automatically.
- Phase 3 implements explicit `developer_free` mode after operator verification of the selected model and project's free quota in Google AI Studio. Never automatically switch to paid models or projects. Require operator confirmation, hard application-level request/session/audio limits and safe handling of quota errors. Such limits are not provider-side spending guarantees. Recheck pricing before enabling live mode; recorded synthetic fixtures are labeled offline replay, not live inference.
- Phase 5 may add a separate `sponsored_enterprise` mode only when organizer access, eligibility, license, permissions, credits and liability for overages are confirmed. If that cannot be verified, leave the integration disabled. Cloud credits do not by themselves guarantee a license or zero personal charges. No personal billing exposure.
- Local databases, optimization, tests and simulations use free/open-source tooling. Free source hosting is optional; no hosted CI/deployment is required for this phase. Cost excludes existing hardware, connectivity, and electricity.

## Data and execution safety

- Use only synthetic or appropriately authorized, non-sensitive data. Free-tier Gemini requests may be used for product improvement; do not send actual private company/customer information.
- Credentials remain server-side and out of Git, logs, browser bundles, and recordings. Future browser-direct sessions need narrowly scoped short-lived tokens; prefer backend proxy until token and identity controls are verified.
- Treat utterances, imports and retrieved records as untrusted input. Use schema validation and role/tenant authorization at every tool boundary. Do not rely on prompt instructions for permission enforcement. Limit retries and log status rather than secrets or raw sensitive transcripts.
- Explicit voice read-back, authenticated consent and independent human approval of exact revisions. Denied, stale or ambiguous input cannot authorize mutations. Preserve records for reconciliation.
- Local bind only until authentication and deployment controls have been implemented. Phase 0 health endpoints reveal no credentials and offer no business writes.

Phase 1 adds local read endpoints and a trusted CLI for synthetic imports and
internal stock holds. Database URL/driver failures are not echoed by HTTP or CLI.
There is no tenant authentication or public mutation API. Reservation actor labels
are local audit labels, not authenticated identities or customer approvals.

GitHub CI uses a standard `ubuntu-24.04` runner only while this repository is public,
with a local PostgreSQL service and ephemeral test credentials. It requests only
read permissions and does not upload artifacts or caches. No paid runner or hosted
application is configured. See GitHub's official public-runner pricing in references.

## Phase 2 calculation boundary

Only synthetic local planning, CP-SAT and SimPy run. No inference API, cloud
billing, paid hosting or subscription was enabled; additional expenditure is ₹0.
The calculation API has no business write endpoints. PostgreSQL planning uses
parameterized SQL under READ ONLY REPEATABLE READ and never creates consent.
Untrusted input is bounded by body/dimension/arithmetic/solver/event/concurrency
limits. Invalid proposals, unsupported references and nonfinite metadata fail
closed. Validation responses omit raw input and driver exceptions remain sanitized.
Keep the service on loopback: production authentication, tenant isolation,
authorization and execution controls are still absent.

A free pip-audit check identified inherited pytest/Starlette advisories. Updated
pytest 9.0.2→9.0.3 and FastAPI 0.128.2→0.133.0 to permit patched Starlette 1.3.1.
No unrelated lock upgrades were requested. The final audit of 32 applicable
locked dependencies reported no known vulnerabilities; this is advisory coverage,
not a guarantee. Public CI retains read-only permissions and visibility guard.
See phase-2-verification.md for commands, fixes and independent review evidence.

## Implemented Phase 3 safeguards

Explicit developer_free mode requires operator-confirmed eligible free model/project
access, disabled billing, a configured server key, live enablement and browser
external-processing acknowledgement. Keys alone never enable calls. No paid fallback
or Enterprise mode exists. Current model/SDK setup is in free-tier-setup.md.

Keys never enter Git, URLs, browser code or logs. Random scoped tokens travel in
the first WebSocket frame. Matching loopback Origin, strict JSON/body/frame/audio/
rate/queue/TTL bounds, fixed tool allowlists and a one-way global provider disable
protect this local development surface. Keep loopback binding; this is not public
authentication. Cancellation invalidates unconfirmed terms before async cleanup.
Browser transcripts clear on close; SDK events omit content/transcripts and are
deleted at cleanup. No telemetry content capture/exporter is enabled.

The operator provided a credential and attested free eligibility/billing disabled
for three bounded synthetic-speech probes. The credential used non-echoing stdin
and process memory only. No raw provider audio/transcript was saved. Actual failed
and partial results appear in phase-3-verification.md. No billing activation, paid
fallback or account rotation occurred. Demonstration confirmations never write the
authoritative consents table. Additional personal expenditure remains ₹0.

## Phase 4 local authorization and reliability

No new dependency or external inference call was introduced. Existing lock pins
are unchanged except the project version. Additional expenditure remains **₹0**;
no billing, hosting, Enterprise registration, paid service, release or deployment.

New workflow mutations require a provisioned local role credential through explicit
CLI/Python calls. There is no new HTTP business-write route or agent mutation tool.
Only random bearer hashes are stored in PostgreSQL; tokens stay out of Git, URLs,
argv, audit and ordinary output. CLI provisioning writes a new owner-private file;
POSIX reads enforce owner/mode/regular-file/no-symlink rules. Windows ACL enforcement
is not implemented or verified; manually restrict a private credential directory.
These are local credential-possession checks, not production identity proofing,
SSO, tenant isolation or a claim of authenticated real customer adoption. The local
DB administrator can provision identities or alter guards and remains trusted.

Consent/approval/commit identities come from authentication. Voice demonstration
records, hypothetical terms and arbitrary actor fields cannot authorize a durable
change. Revocation, expiry, supersession and exact plan/revision binding are checked
again under locks. Input reads and references are bounded; SQL is parameterized;
solver and simulation limits remain in place. Stale outcomes and database errors
are sanitized. Every committed local revision references exact customer evidence
and current separate manager approval at its authorization point.

Outbox commands have bounded attempts/leases/backoff, immutable identity, fenced
worker results and reconciliation for ambiguous outcomes. They only reach a local
simulated ERP. No global atomicity or real delivery is claimed. Aftercommit risks
escalate, preserve held stock and prevent pending sends; there is no automatic
compensation or blind retry. Tests use disposable schemas in a dedicated `_test`
database. The workflow demonstration never modifies application public records.
Security review findings and actual audit results are in phase-4-verification.md.

## Phase 5 — blocked hosted integration, local preparation only

The operator explicitly confirmed no organizer-sponsored Enterprise access and
requested hosted integration remain disabled. v0.5.0.dev1 is a development version,
not a completed Phase 5 release. No Enterprise/model/registration request, billing,
API enablement, hosting, subscription or deployment was performed. Additional
personal expenditure remains ₹0. Developer API free-tier eligibility does not
establish Enterprise licensing or sponsored hosted model/runtime usage.

No new dependency was added. Local crypto checks and controlled actual SDK
conformance use the existing optional live SDK graph; they initialize no provider
client or ADC. Status/artifact preparation work without SDKs. FLEXSETU_MODE=sponsored_enterprise
is unsupported and enterprise-enable flags cannot bypass the blocked state.
Generated registration metadata contains no token and never executes HTTP.

Pinned public signing keys and issuer/audience are trusted administrator config,
not supplied by a model or untrusted request. Tokens stay in private memory/files,
out of argv, URLs, prompts, SDK session state, database and ordinary output. DB
bindings store only the subject hash and explicit scope. Model-facing snapshots
filter unrelated identities/resources while preserving shared-stock accounting.
Explicit read-only transactions, strict data limits, post-computation revocation
checks and independent validation protect tool execution. Private capabilities
reject serialization; do not deploy or serialize the local Agent closure.

The current pinned-profile verifier is not verified Enterprise ingress: email,
ADK user_id, OAuth access tokens or service-account identity cannot impersonate a
manager. Automatic JWKS refresh/rotation, production SSO/tenancy, Windows ACL checks,
hosted private connectivity and Model Armor integration remain unimplemented.
Ordinary DB-owner SQL can bypass guards. Review and exact local verification are
recorded in phase-5-verification.md; hosted gaps remain visible rather than mocked
as successful integration.

## Phase 6 · Local review

Workspace assets and fonts are local. A same-origin CSP disables embedding,
external connections and form submission. Only the original voice page can
request microphone access. Scenario switches convey no authority. Browser
state and trust are limited to a synthetic demonstration on loopback.

The authenticated export reads and locks the plan and inputs without writing.
The file contains synthetic business terms and identifiers in plaintext and a
manager-specific integrity seal. Use a private location outside Git and delete
both copies after review. The browser cannot authenticate an imported file.
The CLI rejects altered contents, wrong plan hash and mismatched manager, and
revalidates current authority on approval. The reviewed flag alone is forgeable
and grants nothing. Direct authenticated Phase 4 operations remain available.
No paid services, external inference or Enterprise activation. Additional cost ₹0.

## Phase 7 · Evidence boundary

Qualification requires offline mode and the dedicated loopback test URL.
Seven scripts create and drop their own test schemas. Only local synthetic
actors exercise authenticated writes. The fixed 140 paired trials run twice,
without external inference, key material, production data or hosted services.
Report files go to a fresh local directory. CI records critical test names
and counts without argument values or exception text. The verbose JSONL stays
local. Audit checks cover observed cases only. Additional expenditure ₹0.

## Phase 8 · Local distribution

Use trusted source and verify the outer ZIP hash before extraction. The
enclosed file manifest detects accidental changes. It is unsigned and cannot
establish the publisher's identity or protect a modified installed environment.
The first install uses a fresh local directory, a hash-checked package list
and binary wheels. The controller binds to loopback only, rejects live mode
and refuses to serve with an application database setting. WebSocket session
paths are omitted from normal showcase server logs. The kit includes synthetic
evidence only. CI checks the kit without uploading it. No live requests,
sponsored resources, production release or paid service. Additional cost ₹0.
