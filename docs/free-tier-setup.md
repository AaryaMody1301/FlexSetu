# Optional eligible free Gemini setup

Offline replay is the default and needs no key. The optional live adapter uses
Google ADK 2.15.1 and Google GenAI 2.34.0 through the Gemini Developer API, with
server-held credentials. The allowlisted model is `gemini-3.8-live`. Official
documentation reviewed on 2 December 2026 lists native audio, tools and free-tier
availability. Availability, quota and eligibility can change and vary by project.

Before enabling live mode, inspect your own project in
[Google AI Studio](https://aistudio.google.com/api-keys), its
[current pricing](https://ai.google.dev/gemini-api/docs/pricing/) and
[project rate limits](https://ai.google.dev/gemini-api/docs/rate-limits).
Confirm the exact model is available on an eligible free tier and billing is
disabled. Do not enable billing, add a payment method, switch to a paid project,
rotate keys to bypass quota or activate Search grounding. Application limits
cannot independently guarantee the account cannot incur charges.

Create a key in that eligible project and keep it in the local server process.
Never put it in Git, an example file, a browser, a URL or a command-line argument.
The application does not load `.env` automatically. Having a key alone does not
enable live mode. The three required flags below are operator attestations,
not an API inspection of the project's billing configuration.

## Linux/macOS

```bash
uv sync --frozen --extra dev --extra live
set +x
read -rsp 'Eligible Gemini API key: ' flexsetu_live_key
export GEMINI_API_KEY="$flexsetu_live_key"
unset flexsetu_live_key
export FLEXSETU_MODE=developer_free
export FLEXSETU_GEMINI_MODEL=gemini-3.8-live
export FLEXSETU_FREE_TIER_CONFIRMED=true
export FLEXSETU_BILLING_DISABLED_CONFIRMED=true
export FLEXSETU_LIVE_ENABLED=true
uv run --frozen --extra dev --extra live python -m flexsetu voice-status
uv run --frozen --extra dev --extra live python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8765 --ws-max-size 16384 --ws-max-queue 16
```

After stopping the server, use `unset GEMINI_API_KEY` and return
`FLEXSETU_MODE=offline`. Do not enable shell tracing around credentials.

## Windows PowerShell

```powershell
uv sync --frozen --extra dev --extra live
$flexsetuSecret = Read-Host "Eligible Gemini API key" -AsSecureString
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", $flexsetuSecret).Password
Remove-Variable flexsetuSecret
$env:FLEXSETU_MODE = "developer_free"
$env:FLEXSETU_GEMINI_MODEL = "gemini-3.8-live"
$env:FLEXSETU_FREE_TIER_CONFIRMED = "true"
$env:FLEXSETU_BILLING_DISABLED_CONFIRMED = "true"
$env:FLEXSETU_LIVE_ENABLED = "true"
uv run --frozen --extra dev --extra live python -m flexsetu voice-status
uv run --frozen --extra dev --extra live python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8765 --ws-max-size 16384 --ws-max-queue 16
```

Afterward, remove the environment credential with
`Remove-Item Env:GEMINI_API_KEY` and select offline mode. These Windows commands
are documented, not claimed as executed in this session.

## Local browser and bounded smoke

Open `http://127.0.0.1:8765/voice` locally. Acknowledge external processing before
starting a developer_free session. Use only synthetic test speech. Select the
customer and language, start microphone or text fallback, then inspect the exact
server-generated read-back. The checkbox acknowledges that exact proposal;
the confirmation button accepts it only for the scoped demonstration session.
There is no authenticated production consent or execution authority.

The optional CLI command sends one synthetic text turn requesting a short spoken
question and reports event/audio counts, without saving audio or transcripts:

```bash
uv run --frozen --extra dev --extra live python -m flexsetu voice-live-smoke --i-confirm-external-processing
```

The command requires all eligibility gates and stays bounded. A failed or partial
result is not successful live acceptance. It does not measure microphone/ASR or
multilingual quality; those require separate declared voice samples. Current
verification, including failed development probes, is in phase-3-verification.md.

## Kill switch and budgets

To disable the provider immediately for the current process and close active
provider connections, send this same-origin local request:

```bash
curl -X POST http://127.0.0.1:8765/v1/voice/provider/disable -H 'Origin: http://127.0.0.1:8765' -H 'Content-Type: application/json' --data '{}'
```

PowerShell equivalent:

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8765/v1/voice/provider/disable" -Headers @{Origin="http://127.0.0.1:8765"} -ContentType "application/json" -Body "{}"
```

There is no enable endpoint; restart with deliberately eligible configuration.
Setting `FLEXSETU_LIVE_ENABLED=false` before startup prevents live mode. Altering
the parent shell after a server starts does not alter that process's environment.

Hard defaults: two concurrent sessions, 180 seconds/session, 30 seconds idle,
2,000,000 input and 4,000,000 output audio bytes, 12 customer interactions, 20 validated
tool calls, three contacts, two questions/customer, one provider connection,
zero automatic retries, 16 queued messages, 16,384-byte WebSocket messages,
6,400-byte input PCM chunks, 20 session starts and three live starts per process.
Environment variables `FLEXSETU_VOICE_<FIELD>` may only reduce limits; see
`VoiceLimits` for exact field names. Process-local counters reset on restart and
are not durable daily spending limits. Do not restart to bypass provider quotas.

Connection loss requires a fresh provider session. Only validated structured
preferences can continue locally; provider context, raw speech and confirmations
are not silently replayed. Offline continuation is explicitly labeled and never
impersonates Gemini. Unsupported modes, models, missing attestations or missing
credentials fail closed. `sponsored_enterprise` remains disabled.

Text messages each consume an interaction. Audio consumes one interaction at the
first valid PCM frame in an activity, rather than once per frame. audio_end,
interruption or an actual terminal provider completion ends that activity.
Intermediate tool completions do not reset it. New audio after a boundary consumes
another interaction; silence frames can conservatively reserve that interaction.

For an authorized synthetic audio-input check, FFmpeg with its free flite filter
can generate a temporary fixture (never commit it):

```bash
mkdir -p artifacts
ffmpeg -f lavfi -i "flite=text='I need twenty units today and twenty units tomorrow.':voice=slt" -ac 1 -ar 16000 -f s16le artifacts/synthetic-voice.pcm
uv run --frozen --extra dev --extra live python -m flexsetu voice-live-smoke --input-pcm artifacts/synthetic-voice.pcm --seconds 60 --max-output-bytes 2000000 --i-confirm-external-processing
```

This optional command is implemented and covered by an offline adapter test.
The recorded genuine development probes used the same audio format and phrase;
post-fix full completion needs its own eligible bounded verification. The command
never confirms terms, saves transcripts or writes orders/inventory.
