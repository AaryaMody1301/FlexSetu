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
