# Cost and security rules

## Strict zero personal spend

- Phase 0 is offline-only. It never initializes any external provider. Do not enable billing, enter payment details, add paid subscriptions, or deploy infrastructure automatically.
- Phase 3 may add explicit `developer_free` mode only after verifying the selected model and project's free quota in Google AI Studio. Never automatically switch to paid models or projects. Require operator confirmation, hard application-level request/session/audio limits and safe handling of quota errors. Such limits are not provider-side spending guarantees. Recheck pricing before enabling live mode; recorded synthetic fixtures are labeled offline replay, not live inference.
- Phase 5 may add a separate `sponsored_enterprise` mode only when organizer access, eligibility, license, permissions, credits and liability for overages are confirmed. If that cannot be verified, leave the integration disabled. Cloud credits do not by themselves guarantee a license or zero personal charges. No personal billing exposure.
- Local databases, optimization, tests and simulations use free/open-source tooling. Free source hosting is optional; no hosted CI/deployment is required for this phase. Cost excludes existing hardware, connectivity, and electricity.

## Data and execution safety

- Use only synthetic or appropriately authorized, non-sensitive data. Free-tier Gemini requests may be used for product improvement; do not send actual private company/customer information.
- Credentials remain server-side and out of Git, logs, browser bundles, and recordings. Future browser-direct sessions need narrowly scoped short-lived tokens; prefer backend proxy until token and identity controls are verified.
- Treat utterances, imports and retrieved records as untrusted input. Use schema validation and role/tenant authorization at every tool boundary. Do not rely on prompt instructions for permission enforcement. Limit retries and log status rather than secrets or raw sensitive transcripts.
- Explicit voice read-back, authenticated consent and independent human approval of exact revisions. Denied, stale or ambiguous input cannot authorize mutations. Preserve records for reconciliation.
- Local bind only until authentication and deployment controls have been implemented. Phase 0 health endpoints reveal no credentials and offer no business writes.
