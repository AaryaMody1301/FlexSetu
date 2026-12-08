# Phase 3 verification — 8 December 2026

## Status

FlexSetu v0.3.0 implements the local Phase 3 voice/text workflow and optional real
ADK/Gemini adapter. Offline, SDK, browser and PostgreSQL verification passed.
**Full live conversation acceptance remains partial**, rather than being declared
complete: genuine English input transcription, correct typed extraction and
native audio output were observed, but the bounded development probes did not
establish clean final interaction completion. Final lifecycle fixes were tested
offline; no additional external call was made after the three-start budget.

Current full suite: **508 passed, 0 failed, 0 skipped**, including **39 real
PostgreSQL tests**. The browser suite passed **16 checks** and the separate PCM/DSP
suite passed **16 checks**. The three original dependency/intentional-input warnings
remain disclosed; they were not suppressed.

## Repository and baseline

Verified PR #2 merged at `2dfaea272fb752f8ecd8272ba6152c5594454b2e`, version 0.2.0,
and main workflow [46831269230](https://github.com/AaryaMody1301/FlexSetu/actions/runs/46831269230)
succeeded for that exact commit. Initial baseline before Phase 3 application edits:
**350 passed, 0 failed, 0 skipped**, including 38 PostgreSQL tests. Created
`phase-3-gemini-voice-intelligence` from verified main. The workspace was initially
clean; existing Phase 2 work was preserved. Main was fetched again after recovery
and still pointed to the same verified base.

The environment became unavailable during the task and was restored on
8 December. The uncommitted work was recovered intact and tested again before
publication. No Phase 3 work is claimed as published merely because local tests
passed; the final PR/report identifies the actual remote commit and hosted checks.

Phase 2 optimizer/ranker/simulator and the original 100-scenario/700-run benchmark
artifacts remain unchanged. Its 16.96% recorded-optimizer improvement and
priority-only targeting's lower loss with more contacts remain visible.

## Environment and commands

Linux x86-64, Python 3.12.14, uv 0.13.9, real rootless PostgreSQL 16.2. The isolated
runtime is a test fixture, not a recommended production patch level. The test role
is not superuser and owns only synthetic application/test databases. PostgreSQL
tests use UUID schemas in a dedicated `_test` database, never SQLite.

Pinned application versions include FastAPI 0.133.0, Starlette 1.3.1, Pydantic 2.14.4,
Psycopg 3.3.0, OR-Tools 9.15.6755, SimPy 4.1.2, websockets 15.0.1 and pytest 9.0.3.
The optional live extra pins Google ADK 2.15.1 and GenAI 2.34.0; ADK's required
GenAI>=2.34,<3 constraint was verified. No unrelated dependency upgrade was needed.

Executed:

```bash
uv lock --check
uv sync --frozen --extra dev --extra live
uv run --frozen --extra dev --extra live python -m pytest --require-postgres
node tests/browser/audio-unit.mjs
FLEXSETU_PLAYWRIGHT_MODULE=/workspace/work/browser-tools/node_modules/playwright/index.mjs FLEXSETU_TEST_PYTHON=.venv/bin/python node tests/browser/voice-browser.mjs
uv build
git diff --check origin/main
```

The workspace's writable scratch cache was supplied through UV_CACHE_DIR. The
rootless database helper started PostgreSQL and the required command together,
then stopped the server. Runtime/data/logs are outside Git. Full standard tests
and CI use offline mode and do not need or receive an API key. CI installs the
optional SDK extra so its real package/type integration is actually tested.

## Verified behavior

| Area | Evidence |
|---|---|
| Existing functionality | Complete Phase 0–2 regression suite, original PostgreSQL concurrency/rollback/idempotency and consistent snapshot cases retained |
| Provider gates | Keys do not enable offline calls; unsupported mode/model, missing eligibility or credentials fail closed; no paid fallback |
| Negotiation | All five kinds, exact observed values outside synthetic probability grids, scope, dates, quantities, corrections, ambiguity, refusal, budgets and no-useful-question cases |
| Confirmation | Exact canonical read-back, acknowledgement and explicit browser hash/version/turn confirmation; stale/duplicate/cross-scope/interrupted/provider confirmation rejected |
| Planning | Confirmed demo overlays re-solve real CP-SAT and pass independent validation; original commitments remain intact; execution authorization stays false |
| SDK compatibility | Actual Agent/Runner/RunConfig/FunctionTool/typed CandidateAnswer declarations, request queue, session service and Event classes with controlled runner; no inference in tests |
| Streaming safety | PCM alignment/chunks/totals, bounded queues, pacing, backpressure, turn/TTL/tool limits, partial events, duplicates, cancellation, GoAway, statuses, watchdog and cleanup |
| Web security | Loopback same-Origin, first-frame token, expiry, wrong Unicode token, single socket ownership, strict body/message/reference validation, deep/duplicate/oversized JSON and sanitized errors |
| Database safety | Real PostgreSQL table snapshots across a complete confirmed voice session show no order/inventory/reservation/consent/audit/approval mutation |
| Privacy | No raw SDK content/transcript in stored events, deletion on close, no handles/key in normalized events; browser uses textContent and clears transient text |

The 36-case frozen multilingual replay corpus matches all labels. The conservative
offline parser now clarifies unsupported magnitude/modifier expressions rather
than dropping words (for example “two hundred”, “half of forty”, “two dozen”).
This is deterministic replay agreement, **not Gemini accuracy**. Hindi/Gujarati/
Marathi question and canonical read-back templates are separately tested.

## Actual browser and application smoke

Playwright 1.58.2 used installed Chromium 156.0.8078.79. It launched actual Uvicorn,
captured an ephemeral synthetic 48kHz microphone source through AudioWorklet,
verified 640-byte/20ms mono PCM16 frames, mute, barge-in/playback flushing, stale
events, input/output backpressure, permission denial, device-ended cleanup,
safe rendering and a 375px viewport without horizontal overflow.

Controlled routed provider events verify UI failure paths; they do not claim
Gemini recognition. The device-ended event is injected, not a claim of physical
hardware removal. Another browser flow uses the **real local backend WebSocket**:
A's 20/20 terms are read back, acknowledged and confirmed, then B's 10/20 terms are
confirmed through a new scoped session carrying only the validated overlay/history.
The independently solved preview has today A=20/B=10/C=30, zero weighted unmet minimum,
60% original on-time fill and authorization false. The refusal CLI safely escalates.

CLI operations voice-status, voice-demo, refusal demo and voice-evaluate were
exercised. The optional live command's configuration gates and PCM adapter path
have controlled offline coverage. The actual external probes below used the same
public provider/protocol implementation with authorized generated PCM.

Packaging built wheel/source archives. The installed wheel was checked outside
the source checkout for valid offline optimization/demo and packaged HTML/JS/CSS,
worklet, multilingual fixture and SQL resources. Minimal offline installation does
not require the Google SDK extra. The source archive includes browser test scripts.

## Genuine Gemini development probes — 2 December 2026

The operator provided a key and explicitly confirmed eligible free-tier access and
disabled billing. Model access was observed through actual Gemini responses; the
project's billing configuration was operator-attested, not independently inspected
through a billing API. No billing, subscription, paid fallback or deployment was
activated. The key travelled through non-echoing stdin into process memory and was
never written to Git, browser code, command-line arguments or application logs.

All three probes used one connection each, gemini-3.8-live, ADK 2.15.1/GenAI 2.34.0,
and the same authorized FFmpeg/flite English synthetic phrase. Input was 107,680
bytes of raw PCM16LE at 16kHz. No raw provider audio/full transcript was persisted.
No further requests were made after the third conservative live start.

| Attempt | Quantity candidate | Native output bytes | Observed outcome |
|---|---:|---:|---|
| Initial generic tool schema |40 (wrong; expected20) |0 |One invalid call, then wrong candidate; premature tool-cycle stopping; no confirmation |
| Typed schema, small output cap |20 |498,720 |Correct candidate, genuine input/output transcription/audio; output budget stopped response |
| Expanded bounded output |20 |1,593,600 |Correct candidate and native speech; local watchdog fired before clean interaction completion was established |

See [machine-readable measurements](data/phase3-live-probes.json). The final
adapter preserves every actual completion status, distinguishes intermediate
turns, handles known normal idle and accounts for received audio playback duration
in its watchdog. It does not fabricate completion. These final changes have offline
SDK regressions but were not given another live call. The precise third timeout
cause remains unproven because raw completion status was not retained.

Of three attempts, two yielded measured first output PCM: 2.1483s and 2.2045s after
send_audio_stream_end returned. Conditional p50=**2.1764s**, nearest-rank
p95=**2.2045s**, observed n=2/attempted n=3; one attempt had no audio, not zero
latency. Playback latency was not measured. These repeated development probes do
not constitute a held-out multilingual experiment: model field/exact-record
accuracy and multilingual voice quality remain unmeasured, held-out n=0.

Every genuine probe stopped at an unconfirmed read-back. Confirmation count was
zero and no database record changed. Live English transport/extraction is genuine
evidence; full post-fix live conversation completion remains an explicit gate.

## Review findings and resolution

Independent work covered provider integration, protocol, browser audio and security.
Final independent review ran 140 then-current offline cases (one PostgreSQL case
deliberately deselected to avoid concurrent server setup), then rechecked focused
regressions. No remaining blocker was reported in inspected local implementation.
The live acceptance limitation is not hidden by that review result.

Resolved with regressions:

- Generic model payload schema and confusion between immediate quantity and total:
  use the actual strict CandidateAnswer tool schema and precise extraction guidance.
- Premature completion/idle errors: preserve real SDK interaction statuses, reject
  partial completion, distinguish intermediate turns, account for playout and use
  the outer session deadline during known idle; no synthetic completion event.
- Native-script tokenization, source-relative dates and conflicting delay inputs.
- Wrong Unicode token TypeError: reject non-ASCII before constant-time comparison.
- Unsupported numeric phrases: require clarification rather than silently reading
  “two hundred” as 2 or “half of forty” as 40.
- Voice turn budget: count audio activities, reset only at explicit/VAD terminal
  boundaries, and do not charge every PCM frame or intermediate tool completion.
- Duplicate socket cleanup ownership and abrupt-disconnect cancellation: invalidate
  unconfirmed state synchronously before cancellable cleanup; close only owned sessions.
- Scoped provider results: remove manager handoff/other-customer metadata.
- Correct transport/domain turn conversion and unpredictable valid session-ID prefix.
- Browser continuation handshake, duplicate acknowledgement and track/context cleanup.
- Provider error UX: use the current turn after invalidation and preserve the safe
  quota/error message after disconnect.

A free pip-audit check of the applicable locked dev/live graph found no known
vulnerabilities (63 applicable packages). Credential-pattern scan and full
base-to-head whitespace checks passed. Existing deprecation warnings are disclosed;
advisory scans are coverage, not a security guarantee. Credentials, raw recordings,
database dumps and caches are not committed.

## Limits, expenditure and publication

Additional personal expenditure: **₹0**, under the operator-confirmed free project.
Used the cloud-runtime guidance, GitHub plugin, official Google/SDK references,
parallel implementation/review agents, pytest, actual PostgreSQL, Microsoft
Playwright, installed Chromium, FFmpeg/flite and free pip-audit. Unavailable
Karpathy/Graphify/Context7/specialized PostgreSQL/security/GH-fix-CI skills are not
claimed as used. No Site registration, hosting or deployment occurred.

Windows/macOS, Python 3.11/3.13, physical microphones, live non-English speech,
held-out model accuracy and fully completed post-fix live conversations remain
unverified. Current UI uses one approved three-customer fixture and minimum
questions; the protocol's five types have separate engine tests. State/counters
are process-local and reset on restart, not durable daily billing limits. ADK's
public events do not forward raw tool-call-cancellation IDs; cancellation is scoped
to the entire transport turn. No provider resumption/automatic confirmation replay.

The final PR targets verified main and stays open. Public-repository CI retains
minimal read permissions, real PostgreSQL, SDK/offline tests, browser checks,
lock/build and committed-whitespace verification; no key/inference is needed in CI.
The final report/PR records exact remote commit and hosted status. No merge or
production release/deployment is performed. Phase 4 can build on these deterministic
proposal/confirmation boundaries; authenticated durable consent, manager approval
and transactional execution are still unimplemented, and the live acceptance gate
should be closed before claiming the complete voice milestone.
