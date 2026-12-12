# Local identity and tool boundary for Enterprise preparation

This is a testable local boundary. It is not verified Gemini Enterprise ingress,
public SSO, Google user identity proof or an authorized hosted deployment.

## Trust chain

1. A trusted operator pins an HTTPS issuer, one audience and 1–8 public RSA keys.
2. The verifier checks a strict bounded JWT envelope, RS256 signature using the
   pinned key, exact issuer/audience/subject and current issued/expiry/not-before
   times. Tokens are at most 16 KiB; keys are 2048–4096 bits; maximum identity age
   and lifetime are one hour. Unknown keys, algorithm confusion, duplicate JSON,
   nonfinite values and URL-based key discovery are rejected.
3. The verified issuer/audience/subject hash selects an explicit local binding.
   Active planner/manager principal and an explicit incident allowlist are checked
   in PostgreSQL. Email, role claims, model text and ADK user_id never grant access.
4. A server-owned ToolSession captures the identity privately. Its tool schemas
   contain no identity credential, principal or role field. Every call reads under
   READ ONLY REPEATABLE READ; expensive work is followed by a fresh transaction's
   authorization check. A revocation visible before that final check blocks output.
5. Only scoped read/calculation results leave the service. Consent, manager approval
   and business execution remain separate Phase 4 authenticated local operations.

The trusted pinned-key configuration determines what issuer signatures are
trusted. The verifier does not discover keys or establish that a certificate came
from Google. The demo uses a freshly generated synthetic key and `.invalid` issuer;
its verified signature is **not** a real Enterprise identity. An arbitrary caller
cannot choose pinned keys through tool arguments. There is no HTTP entry point for
raw identity assertions or OAuth callbacks in this phase.

## Revocation, state and data minimization

Binding identity/scope are immutable and revocation is permanent. Revoked bindings
cannot be silently reassigned or reactivated; credential/principal changes are
checked from current database state. Audit contains binding ID, principal and scope
metadata, never raw token, subject or email. Ordinary database-owner SQL remains
outside this boundary and can alter guards. No administrator-proof audit claim.

Migration 006 limits each binding to one original grant in the immutable audit
log. An incident must occur in both the binding table and that grant. PostgreSQL
checks new rows at transaction commit so the administrator can create the scope
and audit entry atomically. The reader also checks the grant before returning
a role, even within an uncommitted transaction. The migration stops if an older
binding has extra incident rows or competing grants. Resolve such discrepancies
through a trusted administrator review before using the tools.

A repeatable-read transaction intentionally sees one consistent snapshot. A new
read after computation observes newly committed revocation. There remains an
irreducible interval between the final local observation and returning data; no
distributed/global revocation atomicity is claimed. No mutation authority is
granted by read results, cached plans or model explanations.

Shared stock accounting still subtracts other orders' holds, while model-facing
snapshots filter unrelated customer/order/source identifiers and resource lots.
Unknown and out-of-scope recovery hashes have the same unavailable response.
Cached plans are ephemeral, limited, scoped to incident/session and independently
validated against the requested scenario. Closing invalidates credentials/cache;
serialization and copying are rejected to prevent accidental credential export.

ADK uses random local user/session IDs, never treating them as user proof. The
controlled lab stores no token in model/session state. SDK events/prompts are not
persisted; NO_CONTENT telemetry is explicit and unsafe content-capture override is
rejected. In-memory sessions are deleted/cleared, and failed/cancelled cleanup
invalidates the tool capability. Returned business results remain scoped and
bounded; they are not authority to execute.

## Hosted gaps

Enterprise may pass user email and OAuth access tokens. Those metadata/access
tokens cannot be substituted for the pinned identity profile here. A separately
verified ingress/provider contract, authenticated gateway, key rotation, token
transport, request isolation and identity-to-backend authorization must be designed
and genuinely verified under sponsored access. No fake headers, model-supplied
email or service-account identity may impersonate a customer/manager. Do not deploy
the request-bound local Agent/ToolSession closure; a hosted factory is absent.
