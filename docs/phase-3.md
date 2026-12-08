# Phase 3 — voice intelligence and agentic negotiation

Version **0.3.0**, branch `phase-3-gemini-voice-intelligence`, based on merged
Phase 2 main `2dfaea272fb752f8ecd8272ba6152c5594454b2e`.

Implemented: one ADK bidirectional streaming agent, a server-side native-audio
adapter, scoped deterministic negotiation, a local browser audio lab and text
fallback, offline replay, exact read-back and explicit session confirmation,
temporary preference overlays, optimizer recalculation and bounded safety gates.
The existing CP-SAT model/ranker/simulator and original Phase 2 evidence remain
unchanged. Current live acceptance limits are explicit in the verification report;
implementation is not a claim of fully verified multilingual voice quality.

## Reproduce offline

```bash
git clone https://github.com/AaryaMody1301/FlexSetu.git
cd FlexSetu
git checkout phase-3-gemini-voice-intelligence
uv sync --frozen --extra dev
uv run --frozen --extra dev python -m flexsetu voice-status
uv run --frozen --extra dev python -m flexsetu voice-demo
uv run --frozen --extra dev python -m flexsetu voice-demo --refusal
uv run --frozen --extra dev python -m flexsetu voice-evaluate
uv run --frozen --extra dev python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8765 --ws-max-size 16384 --ws-max-queue 16
```

Use these same `uv` commands in Windows PowerShell after `Set-Location FlexSetu`.
Install Python 3.12 and `py -3.12 -m pip install uv==0.13.9` if needed. Windows is
documented, not runtime-verified here. Offline mode does not initialize the optional
Google SDK client or make AI requests. Installing the `live` extra is necessary for
SDK compatibility tests and actual Gemini access, not ordinary offline use.

Open the local `/voice` route on request. The browser selects a synthetic
incident/customer/language, displays the optimizer question, captures microphone
PCM, supports playback/mute/interruption/end, renders transient transcripts and
exact terms, and requires checkbox acknowledgement plus an explicit confirmation
button. Permission denial, disconnection and device-ended events preserve text
fallback and release tracks/audio resources. English, Hindi, Gujarati, Marathi,
Hinglish and Gujarati-English are selectable; live quality is separately measured.

`voice-demo` uses declared scripted answers through the actual protocol and CP-SAT:
A confirms 20 today/20 tomorrow, B confirms 10 today/20 tomorrow, C retains its
original 30-today requirement. The independently validated preview gives
today A=20/B=10/C=30, tomorrow A=20/B=20/C=0, 3/3 modeled minima and 60% original
on-time unit fill. The refusal variant safely escalates without a confirmation.
Neither command writes inventory, orders, reservations, audit or consent.

`voice-evaluate` scores 36 frozen replay labels. It reports deterministic agreement
and null model accuracy/latency; it is not a measurement of Gemini comprehension.
No hidden evaluation answers are passed to provider context or the ranker.

## Components and session flow

- `voice_protocol.py`: strict candidate, normalized term/read-back and confirmation
  records; backend-owned transitions; exact observed values outside synthetic
  outcome grids; source-clock date mapping; cached bounded ranking; temporary overlays.
- `voice_provider.py`: offline transport and actual ADK Runner.run_live adapter,
  typed FunctionTool payloads, normalized events, bounded queues/attempts/tools,
  privacy-preserving in-memory sessions and sanitized failures.
- `voice_api.py`: same-origin loopback checks, random session/token scope, first-frame
  authentication, frame/rate/audio/TTL limits, serialized state, one-way global
  provider disable, counters and cancellation-safe cleanup.
- `voice_web/`: buildless accessible local interface, AudioWorklet, streaming
  resampling/mono/PCM16, bounded playback, browser backpressure and explicit confirmation.
- `voice_cli.py`: safe configuration inspection, scripted demo/evaluation and an
  optional bounded real-provider smoke command.

The backend selects questions using the existing rank_questions function. Gemini
suggests typed candidates; deterministic validation handles quantities, supported
alternatives, exact bucket deadlines, scope and turns. Read-back hashes include
session/customer/order/question/version/terms and source identity. The model has
no acknowledgement, confirmation, inventory, consent or approval tool.
Browser confirmation alone can apply the exact temporary demonstration overlay.
Speech, partial model output, silence, stale hashes and reconnection cannot confirm.

## HTTP/WebSocket operations

| Operation | Boundary |
|---|---|
| GET `/voice` and `/voice/assets/{name}` | Static allowlisted local interface, restrictive CSP |
| GET `/v1/voice/capabilities` | Mode, formats, limits and non-sensitive process counters |
| POST `/v1/voice/sessions` | Approved synthetic incident/customer/language and optional external-processing acknowledgement |
| WS `/v1/voice/sessions/{id}/stream` | Matching loopback Origin; first frame `{type:"authenticate", token}` |
| POST `/v1/voice/provider/disable` | Same-origin one-way disable; closes active providers; restart to enable |

Session creation returns `session_id`, `token` and a scoped `view`. Never put the
token in a URL. WebSocket client messages: text, audio, audio_end, interrupt,
readback_ack, confirm, reject and end. Server messages: ready/state views, provider
events, sanitized error and closed. Numeric domain turns are represented as strings
in transport; confirmation binds exact proposal hash/version/current turn. Audio
is base64 PCM16LE in bounded JSON messages. Model tool events are display metadata,
not instructions for the browser to execute a second time.

A completed/closed session can be continued once using `previous_session_id` and
`previous_token` on creation. Only its validated overlay and contact/refusal counts
carry forward. The new customer gets a new scoped session/token/provider context.
This is a local test manager workflow, not a production identity/authentication system.

## Verification and Phase 4 boundary

```bash
uv lock --check
uv sync --frozen --extra dev --extra live
uv run --frozen --extra dev --extra live python -m pytest --require-postgres
node tests/browser/audio-unit.mjs
uv build
git diff --check origin/main
```

Use the dedicated PostgreSQL setup from README. Browser commands and their
controlled-microphone methodology are in `tests/browser/README.md`. Live setup is
in [free-tier-setup.md](free-tier-setup.md). Model/SDK details, exact status and
measured evidence are in [verification](phase-3-verification.md),
[voice architecture](voice-architecture.md), [protocol](negotiation-protocol.md)
and [evaluation](voice-evaluation.md).

No durable authenticated consent ledger, manager approval, business mutation,
transactional execution, outbox, reconciliation, real ERP, Enterprise deployment
or production frontend is implemented. All plans retain
`authorized_for_execution=false`. Additional personal expenditure is ₹0 under
the operator-confirmed free project; no billing or paid service was activated.
