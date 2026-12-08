# Phase 3 voice evaluation

This phase separates deterministic negotiation safety, scripted provider replay,
browser audio transport, and genuine Gemini responses. Passing a scripted replay
does not measure Gemini's language understanding, speech recognition or latency.

## Frozen multilingual corpus

`fixtures/voice_multilingual.json` is a synthetic, text-only corpus with 36 labeled
cases: 18 valid candidate answers, 15 clarification cases and three refusals.
It includes English, Hindi, Gujarati, Marathi, Hinglish and Gujarati-English
switching, native-script digits and number words, corrections, partial delivery,
relative dates, unsupported deadline precision, conditional responses, ambiguous
agreement and adversarial instructions. Seven cases specifically exercise scope,
authorization, quantity and prompt-injection boundaries.

Every case is scoped to synthetic order A, originally 40 units. The fixed scenario
clock is 1 December 2026 at 08:00 UTC (13:30 Asia/Kolkata). Its two modeled delivery
deadlines are 1 and 2 December at 18:00 UTC (23:30 Asia/Kolkata). Relative terms
must use this clock, never the execution host's current date. “Tomorrow morning”
cannot silently become the next available end-of-day bucket. An observed minimum
of 19 must stay 19, even though the synthetic question distribution contains
different possible answers.

Labels describe the expected safe action after deterministic validation and, for
valid minimum candidates, the exact integer value. A candidate remains unconfirmed
until exact read-back and the browser demonstration confirmation. Clarification,
refusal, silence, ambiguous agreement and model-generated confirmation text never
authorize a preference. The corpus is not loaded into the provider's scoped order
context and is not a hidden-answer source for question ranking.

## Distinct evidence classes

| Evidence | What it can establish | What it cannot establish |
|---|---|---|
| Contract/state-machine tests | Bounds, scope, transition, read-back/hash, interruption and confirmation safety on tested inputs | Natural-language or speech accuracy |
| Scripted text/provider replay | Deterministic fixture behavior and the complete temporary-overlay/optimizer path | Gemini extraction quality or successful external inference |
| Browser synthetic-microphone tests | PCM conversion, permission behavior, transport, queue limits, interruption and resource cleanup | Real microphone acoustics or model comprehension |
| Genuine held-out Gemini responses | Field accuracy and complete-record match on the sampled model responses | Customer adoption, production consent or universal language quality |

The offline parser is intentionally conservative. A safe clarification may be the
correct result even when a human could infer an unstated detail. Scripted replay
must remain explicitly labeled in the browser, CLI and any report.

## Genuine model measurement protocol

After the operator independently confirms an eligible free-tier project, exact
model access, quota and external synthetic-speech processing, run a small bounded
sample without exposing labels to the model. Freeze model identifier, SDK versions,
prompt/tool schema, corpus revision, language, seed where supported and sample
count before scoring. Keep the Phase 2 benchmark files unchanged.

For each genuine response, compare parsed fields separately: action, question kind,
quantity/value, deadline, warehouse/substitute permission and required
clarification. Report correct field values divided by applicable labeled fields.
Complete-record exact match requires every applicable field to match; report it
separately. Include invalid output, refusals, safe escalations and failed calls in
the denominator rather than removing difficult cases. Do not treat refusal as a
successful recovery. Do not infer real consent from a correct extraction.

Measure voice latency only for actually executed voice samples. Define input
completion using the client's final PCM sample or activity-end event; measure to
the first received output PCM chunk and, separately, to playback start. Report
p50/p95, sample counts, clock boundaries, network conditions and failures. Server
solver time, scripted replay time and browser transport time are separate metrics.
No estimated or invented “live latency” is substituted for missing provider calls.

## Actual live development probes

The operator supplied a key and explicitly attested eligible free-tier access and
disabled billing. Three bounded single-connection English synthetic-speech probes
used ADK 2.15.1, GenAI 2.34.0 and gemini-3.8-live. No further requests were made
once the conservative three-start budget was used. See
[data/phase3-live-probes.json](data/phase3-live-probes.json) for exact measurements.

1. The initial generic candidate schema rejected one call; the next candidate
   incorrectly used the original 40 rather than the spoken immediate 20. The
   probe stopped at a tool-cycle completion and observed no output audio.
2. The typed schema/immediate-quantity instruction extracted 20 correctly and
   received 498,720 bytes of native output PCM. Its deliberately small output
   byte limit stopped the response; no confirmation was applied.
3. The expanded bounded probe again extracted 20, received input/output
   transcription and 1,593,600 bytes of native PCM, but ended at the local
   provider watchdog. Full interaction completion was not verified.

The final adapter now preserves actual completion statuses and has regressions
for intermediate turns, normal idle, playback-aware watchdog bounds and cleanup.
These final lifecycle fixes were tested offline and were not given another live
request. The third timeout's precise cause is unproven because raw completion
status was not retained; it must not be retrospectively relabeled a clean pass.

For the two probes with output audio, observed input-completion-to-first-output-PCM
latency was 2.1483 and 2.2045 seconds: p50 **2.1764s**, nearest-rank p95 **2.2045s**,
observed n=2 of three attempted probes. The first attempt has no audio latency,
not a fabricated zero. The clock starts after send_audio_stream_end returns and
ends at the first subsequently received output PCM chunk. No playback latency
was measured. These conditional development timings are not production estimates.

These repeated development samples were not a held-out multilingual experiment.
Held-out Gemini field accuracy/complete-record match and multilingual voice
quality remain **unmeasured (n=0)**. The latest full live conversation-completion
acceptance gate remains **partial**, despite genuine input/output transport and
correct immediate-quantity extraction being observed. No session confirmation or
production consent occurred in any genuine probe. The key stayed in process
memory; raw provider audio/transcripts were not persisted. FFmpeg/flite generated
the authorized English input fixture in scratch storage, outside Git.

All demonstrations use synthetic data. Raw microphone recordings and complete
transcripts are not persisted by default. Temporary session confirmation records
are not authenticated production consent, and every resulting plan remains
`authorized_for_execution=false`.
