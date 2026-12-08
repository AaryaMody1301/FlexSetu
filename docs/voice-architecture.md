# Phase 3 voice architecture

FlexSetu keeps conversation transport separate from deterministic business state.
The local browser sends bounded signed PCM16LE audio or text over a scoped local
WebSocket. `voice_api.py` owns Origin/token checks, session lifetime, message
validation and explicit browser confirmation. `voice_protocol.py` owns candidate
validation, exact read-back, proposal hashes, interruption and confirmation state.
The existing Phase 2 ranker and CP-SAT optimizer remain the source of business
mathematics. Neither browser speech nor provider callbacks can execute recovery.

## Provider abstraction

`voice_provider.create_provider(mode, context, tools, ...)` creates one isolated
transport. It supports async context management and `send_text`, `send_audio`,
`audio_end`, `interrupt`, `events` and `close`. SDK imports occur only when the
explicit live adapter starts. An API key alone never changes offline mode.

The default OfflineProvider acknowledges deterministic scripted transport and
PCM receipt. It performs no external request and no speech recognition. Offline
text understanding and labeled answer replay are separate protocol operations;
transport acknowledgements do not impersonate Gemini responses.

AdkLiveProvider uses the actual Google ADK `Runner.run_live` API with
`LiveRequestQueue`, one Agent, `StreamingMode.BIDI`, audio output and input/output
transcription configs. Google GenAI provides the server-side Developer API
connection. Dependencies are optional `live` extra pins:

- Google ADK **2.15.1** (Python >=3.11; Apache-2.0 distribution).
- Google GenAI SDK **2.34.0** (Python >=3.11; Apache-2.0).

ADK 2.15.1 requires GenAI >=2.34,<3. The independently current GenAI 3.x series
does not satisfy that constraint, so it was deliberately not selected. Existing
FastAPI, Pydantic and Phase 2 dependency pins satisfy the ADK constraints.

The selected allowlisted model is **`gemini-3.8-live`**. Current official model
documentation describes audio input/output, function calls and Live support, and
published pricing includes a free tier. Those public statements do not establish
project-specific access, quota or billing safety. Live use requires the operator's
separate free-tier and billing-disabled attestation plus the application gates.
No paid model, alternate account or automatic fallback is selected.

## Audio and event semantics

Input is raw mono signed 16-bit little-endian PCM at **16 kHz**, not compressed
MediaRecorder output. Output is PCM at **24 kHz**. The browser handles device-rate
resampling and mono conversion before upload. Provider input frames are capped at
16,384 bytes and must contain whole samples. Input and output byte totals are
bounded. SDK output blobs are split into bounded browser chunks.

Automatic server VAD remains enabled. `audio_end` uses ADK's supported
`send_audio_stream_end` signal when the mic stops or mutes. The configuration uses
start-of-activity interruption semantics. Browser barge-in immediately flushes
local playback and invalidates the protocol turn; provider interruption also
rejects tool calls tagged with the cancelled turn. Microphone audio arriving
later carries a fresh transport turn identifier.

Normalized events include text, input/output transcripts, PCM audio, tool
call/response metadata, usage, interruption, turn completion and sanitized errors.
Partial events are display hints. A partial tool event is not eligible for
execution. Current SDK tool events are automatically executed by ADK; the browser
must never execute the normalized display event a second time.

Every real SDK `turn_complete` is preserved with its `interaction_status`, including
intermediate tool cycles. IDLE sets `interaction_complete=true`; when a model
omits interaction status, the SDK's documented legacy turn_complete fallback is
used. Explicit IN_PROGRESS, REQUIRES_ACTION and UNSPECIFIED remain nonterminal
transport signals, never proof of read-back or customer confirmation. After
a completed interaction, ordinary silence waits for the next customer input under the
outer session idle/expiry limits instead of becoming a provider failure. A live
test must observe actual output audio to claim spoken response, and must not stop
at an intermediate tool cycle merely because a candidate exists. The inactivity
watchdog also permits the playback duration of already-received bounded PCM,
because native output can arrive in bursts faster than real time. This extends a
bounded wait and never creates a completion signal. Missing completion after that
wait remains an error; it is not reclassified as a successful live test.

ADK's public Event does not expose raw Gemini `tool_call_cancellation` identifiers
in this pinned release. Application interruption instead invalidates the entire
turn, rejecting its pending tool callbacks. This limitation is distinct from a
claim that every upstream cancellation field is forwarded.

## Bounded tools and proposal safety

Only these callbacks can be registered: get_context, next_question,
submit_candidate, request_clarification, prepare_readback, confirmation_status and
recovery_preview. There are no reservation, SQL, HTTP, filesystem, approval,
execution or confirmation tools. Agent context contains one scoped synthetic
customer and current question, never hidden oracle answers or other orders.

Every tool declaration requires an exact transport `turn_id` and structured
`payload`. The submit_candidate payload uses the actual strict CandidateAnswer
Pydantic schema, including session/customer/order/question scope, integer protocol
turn and answer kind. The provider converts that model to a plain bounded dict
before the deterministic callback. Observed quantities are never snapped to the
ranker's synthetic candidate outcomes. The instruction distinguishes the
immediate quantity from the full order total and asks the model to speak the exact
server read-back after successful validation. Model instructions are not authority:
the backend still rejects invalid or cross-scope candidates.

Calls are bounded, serialized and idempotent by provider call ID. Reusing an ID
with changed name/turn/payload fails. Stale/cancelled turn IDs, partial calls,
unknown tools, nonfinite/oversized arguments and excessive calls fail closed.
Tool callback errors and timeouts return fixed safe codes rather than raw SDK
payloads or credentials. Only explicit browser confirmation can accept the exact
current session proposal; every recovery preview remains non-executable.

## Lifecycle, privacy and failures

Both directions have bounded queues. Backpressure becomes an explicit limit or
timeout failure; queues do not grow indefinitely. SDK HTTP retries are set to one
attempt. A Gemini model wrapper also caps actual live connections to **one**,
because ADK can otherwise internally reconnect after GoAway or resumption signals.
No provider resumption handle reaches the browser or application logs. Connection
loss requires an explicit fresh provider session; confirmations are never replayed.

The SDK client explicitly selects the Developer API (`enterprise=False`), the
official generativelanguage endpoint, a server-held key and bounded request time.
Vertex/Enterprise credentials and ambient model routing cannot silently replace
this choice. Library content logs are suppressed; no telemetry exporter is
installed and message-content capture is disabled for the ADK run. A specialized
in-memory session service keeps only bounded metadata events without raw content,
transcripts, audio or resumption updates. Audio artifact storage is disabled.
Session close cancels work, closes the queue/client/runner, deletes the ADK session
and clears temporary callback/context caches. Browser transcript display is
temporary and does not create server transcript storage.

429, 401/403, 503, generic rejection, timeout, queue/audio limits and connection
closure are surfaced as sanitized categories. No retry can switch to a paid model.
Process-local session/call/byte limits are resource guards, not a durable daily
billing control. See free-tier-setup.md for operator eligibility and voice-evaluation.md
for the distinction between scripted, browser transport and genuine model evidence.

## Official references reviewed 2 December 2026

- [Model and capabilities](https://aistudio.google.com/docs/models/gemini-3.8-live).
- [Pricing](https://aistudio.google.com/docs/pricing#gemini-3.8-live).
- [Live audio formats and server proxy](https://aistudio.google.com/docs/live-api).
- [Function calls](https://aistudio.google.com/docs/live-api/tools).
- [Session management](https://aistudio.google.com/docs/live-api/session-management).
- [Supported languages and interruption](https://aistudio.google.com/docs/live-api/capabilities).
- [Google ADK source](https://github.com/google/adk-python).
- [ADK distribution](https://pypi.org/project/google-adk/2.15.1/).
- [Compatible GenAI distribution](https://pypi.org/project/google-genai/2.34.0/).

The official language table includes English, Hindi, Gujarati and Marathi, with
natural language switching described for native audio models. Actual multilingual
accuracy and latency require held-out real model measurements; support in a model
capability table is not an accuracy result for FlexSetu.
