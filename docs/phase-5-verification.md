# Phase 5 preparation verification — 11–12 December 2026

## Status: local preparation verified, hosted milestone blocked

FlexSetu **0.5.0.dev1** deliberately does **not** claim Phase 5 complete. The
operator confirmed no sponsored Enterprise access and explicitly requested hosted
integration stay disabled. No actual Enterprise app/agent registration, hosted
ADK service, verified Enterprise identity ingress or Enterprise inference exists.
No cloud API/resource/billing enablement, release or deployment occurred. External
inference/hosted attempts during this phase: **0**. Additional spend: **₹0**.

Implemented locally: pinned-signature identity and explicit incident-role bindings,
five scoped actual backend read/calculation tools, controlled actual ADK dispatch,
bounded local CLI/demo and non-executing registration metadata. These are useful
preparation, not a substitute for hosted evidence. Phase 3's full live conversation
acceptance remains partial. Phase 2/3/4 archived evidence is unchanged.

## Repository and baseline

Working tree/remotes inspected and origin fetched before edits. PR #4 had been
merged by the user into main at `07594f1d459f50ee3947cce3e0df492284dfa971`.
Exact-head main workflow
[48727099744](https://github.com/AaryaMody1301/FlexSetu/actions/runs/48727099744)
was successful. Local main fast-forwarded to that verified base; created
`phase-5-enterprise-integration-preparation`. No existing changes were overwritten.

Current baseline rerun: **644 passed, 0 failed, 0 skipped**, including **138 real
PostgreSQL cases**, three disclosed warnings, 75.70 seconds. Sponsored access was
asked about separately from the earlier Gemini Developer key; the operator's
negative answer is the definitive hosted block, not an inferred permission.

## Final tests and runtime

**796 passed, 0 failed, 0 skipped**, including **175 real PostgreSQL cases**,
88.08 seconds. Independent collection counted 796/175. There are 152 added tests
and 37 additional PostgreSQL cases. The three existing warnings remain: Starlette/
httpx deprecation, AnyIO portal alias deprecation and intentional Pydantic warning
in the mutated-input regression. None was suppressed. Controlled ADK runs may
log missing usage metadata: there is no provider usage because no inference ran.

Linux x86-64, Python 3.12.14, uv 0.13.9, actual rootless PostgreSQL 16.2 on loopback.
The database is a test runtime, not a production patch recommendation. Tests use
owned UUID schemas in a dedicated `_test` database; the role is not superuser.
No SQLite substitution. Optional ADK 2.15.1/GenAI 2.34.0 and existing auth/crypto
packages were reused. No application dependency changed; uv.lock changes only
the project version. Base offline/status/artifact operation imports no Google SDK.

Executed:

```bash
uv lock --check
uv sync --frozen --extra dev --extra live
uv run --frozen --extra dev --extra live python -m pytest --require-postgres --junitxml=/tmp/phase5-pytest.xml
uv run --frozen --extra dev python -m flexsetu enterprise-status
uv run --frozen --extra dev python -m flexsetu enterprise-registration-artifact fixtures/enterprise-target.json
uv run --frozen --extra dev --extra live python -m flexsetu enterprise-demo
node tests/browser/audio-unit.mjs
FLEXSETU_PLAYWRIGHT_MODULE=/workspace/work/browser-tools/node_modules/playwright/index.mjs FLEXSETU_TEST_PYTHON=.venv/bin/python node tests/browser/voice-browser.mjs
uv build
python -m compileall -q src
git diff --check origin/main
```

The writable Cloud cache uses UV_CACHE_DIR. Set test URLs using the Linux/
PowerShell examples in phase-5.md and README. Windows/macOS/Python 3.11/3.13 were
not run. Public CI retains read-only permissions, PostgreSQL, SDK/offline tests,
browser checks and lock/build/whitespace checks; no key or inference is needed.

## Verified boundaries

| Area | Actual evidence |
|---|---|
| Crypto | Real RSA signatures, issuer/audience/subject/time checks, strict expiry, max age/lifetime, pinned key/algorithm, forged/unknown-key/confusion/duplicate/nonfinite/deep token rejection; no network |
| Identity | Explicit incident scope and current active planner/manager; signed email/role claims and ADK user IDs never grant authority; revocation/permanent immutable binding |
| Data scope | Shared-resource availability remains correct, other orders' holds stay unavailable, unrelated identity/source/resource data removed from model context |
| Tools | Five real PostgreSQL/CP-SAT/SimPy operations; before/after business/audit state unchanged; same-session refs, unknown/private hash indistinguishability, corrupted solver output fails closed |
| Work bounds | Call, TTL, input/output/cache/solver/scenario/concurrency limits; attempted failures count, post-computation fresh authorization, immediate cancellation invalidation |
| ADK | Actual Agent/typed FunctionTool/Runner/Event/FunctionResponse/session APIs, closed controlled BaseLlm model, no provider/client construction, no mutation/identity tool parameters |
| Cleanup | Session deletion/memory erasure, no raw SDK content persistence, NO_CONTENT telemetry; failed or cancelled cleanup closes capability, safe non-success status |
| Credential export | Private tokens outside prompts/state/argv/output, owner-private bounded regular-file reads, no symlink/directory/FIFO exposure, identity-bound session serialization/copy rejected |
| Hosted gate | Status and all artifacts remain blocked/non-executable; valid resource syntax or enable flags cannot create access or activate sponsored mode |
| Integration | Existing voice and Phase 0–4 behavior retained; no new HTTP business-write routes or model execution tools |

Independent identity/tool/SDK implementation and security review were used. Review
found two cleanup defects: an ordinary failed cleanup and cancellation during
cleanup after completed tool work could leave the capability usable. Final code
keeps cleanup incomplete until all awaits succeed, erases stores/model state and
invalidates on either failure/cancellation. Independent regressions passed.
The CLI reader was tightened to validate/close its descriptor on every path.
Serialization is explicitly rejected rather than merely warned against. No
remaining blocker was found in the inspected **local preparation**; that review
does not certify hosted identity or deployment.

Follow-up review reproduced seven additional failures on the original draft.
Direct SQL could append an incident to an existing binding or write a second grant.
Migration 006 adds a unique grant per binding and verifies incident membership
against that grant at commit and on each identity read. Upgrade tests exercise
both an intact 005 database and a mismatched one. The latter fails closed without
changing or deleting the prior records. No migration checksum was rewritten.
Four malformed issuer strings and a signed JSON number overflowing to infinity
were also accepted. The verifier now rejects ambiguous authorities, whitespace
and nonfinite decoded numbers, including nested claims. The regression suite
covers all seven cases plus uncommitted scope and both upgrade paths.

Fresh free pip-audit 2.9.0 of the frozen applicable dev/live graph: **63 packages,
0 known vulnerabilities**, no suppression. Fully pinned transitive packages were
exported and audited with --disable-pip/--no-deps and a writable local cache.
Credential-pattern scans and full base-to-head whitespace/doc-link checks passed.
No private key, real API key, raw JWT, DB dump, transcript, recording or cache is
committed. Generated test private keys/tokens are ephemeral or test-only private
scratch files. An advisory scan is coverage, not a security guarantee.

## Application, browser, package and demo evidence

**16 actual Chromium/Playwright browser checks and 16 PCM/DSP checks passed.**
Actual Uvicorn, synthetic microphone/AudioWorklet capture, playback/backpressure,
safe rendering, mobile layout and actual A→B backend confirmation remain intact.
Controlled provider events are still labeled, not Gemini recognition evidence.

Wheel/source archives built. The base-only installed development wheel was run
from `/tmp` using Python `-I`, with optional Google SDK absent. Offline optimization,
voice demo/status and enterprise-status worked; status stayed BLOCKED. All six
SQL migrations and packaged resources were present. A real installed-wheel Uvicorn
server against a unique PostgreSQL schema returned healthy/ready phase 5, orders,
voice and capabilities with phase_5_complete=false/hosted_enabled=false. Six tested
HTTP business-write paths returned 404/405. Orders/stock/consents stayed unchanged,
the server stopped and its owned smoke schema was removed.

The [actual local demo](data/phase5-enterprise-demo.json) completed in **1.3207s**
(one run, local elapsed time only). It exercised all five backend tools and actual
ADK Runner dispatch consuming two real SDK tool responses, with cleanup complete.
It verified revoked binding, wrong incident, injected role and forbidden mutation
rejections. Tool calls preserved business/audit records and originals. Its proposed
first-bucket allocation is A20/B10/C30, independently valid OPTIMAL. Actual delivered
units remain zero; simulated outcomes are not customer delivery. The signing key/
issuer/subject are explicitly synthetic, not Google/Enterprise authentication.
Its setup writes are labeled local administrator actions, not model authority.
The disposable schema was removed after success, with failure cleanup also tested.

[Readiness](data/phase5-enterprise-status.json) and the
[registration artifact](data/phase5-registration-artifact.json) explicitly record
incomplete/blocked status, no verified cloud resources and execution disabled.
Artifact syntax was checked against current official registration documentation;
no HTTP request was sent. There is no hosted latency, Gemini accuracy, actual
customer consent, adoption, real ERP saving or real financial result to report.

## Remaining Phase 5 exit gates

Verified sponsored Enterprise licensing/app/Admin/API/creation quota, hosted Agent
Runtime and model use with no personal overage exposure, actual trusted user ingress,
OAuth scopes/key rotation, a request-isolated hosted factory, private backend access,
application protection and genuine registration/invocation/failure evidence remain
unimplemented/unverified. Credits alone do not establish licenses or zero liability.
Enterprise-provided email or OAuth access tokens cannot be treated as this local
pinned identity proof. The request-bound local Agent closure must not be serialized
or deployed; its private tool session actively rejects serialization.

The DB stays loopback-only. No production SSO/tenancy, automatic key discovery,
Windows ACL enforcement, real ERP or hosted app exists. Ordinary DB-owner SQL can
bypass guards. Phase 3 live completion remains partial. See phase-5.md and
enterprise-identity.md for the exact trust and deployment boundary.

Used Cloud Runtime guidance, GitHub plugin, official Google/installed SDK sources,
parallel implementation/review agents, pytest, actual PostgreSQL, OR-Tools, SimPy,
Playwright/Chromium and free pip-audit. No unavailable skill or Enterprise connector
is claimed. Publication is a draft PR for local preparation, not a completed hosted
milestone. The PR/final report verifies the exact remote commit and hosted CI;
no automatic merge, final release or deployment is performed.
