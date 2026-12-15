# Evaluation protocol

## Baselines and experiment

Use the same seeded instances and disruptions, original order terms, cost weights and contact limits. Compare FCFS, priority allocation, optimizer with existing recorded data, FlexSetu with elicitation, and an oracle optimizer with all true acceptable preferences. Also compare negotiation targeting against random and priority-only contact ordering under the same information and contact budgets. The oracle is an idealized information reference, not a guaranteed achievable result. Only claim an objective bound when identical objectives, feasible-set inclusion and optimum proofs justify it; Phase 2 makes no general bound claim. Do not assign invented preferences to a real customer.

Run cases with consent refusal, limited same-day supply, delayed/cancelled replenishment, revoked consent, ambiguous multilingual input, duplicates, stale snapshot, concurrent commits, API outage, injection in customer text, unauthorized customer access, disconnected voice and rejected ERP update. Include cases where no approach can satisfy all constraints. Freeze seeds and metric definitions before running tests; report sample sizes, distribution and individual failures.

## Metrics (targets, not achieved)

- Original on-time unit fill = units delivered by original deadline / ordered units. Revised on-time fill uses agreed revised deadlines and is reported separately.
- Customer minima met = affected customers whose negotiated minimum is delivered within its deadline / eligible affected customers. Evaluation uses the same ground-truth synthetic preferences for all baselines; a baseline's score does not imply consent for its actions.
- Weighted unmet minimum = sum over customer/deadline pairs of priority weight times max(0, minimum - delivered by deadline). Predefine weights and avoid double-counting repeated cumulative deadlines. Target >=20% relative reduction versus a strong baseline on cases with nonzero baseline loss; report absolute change for zero-baseline cases.
- Coordination effort = measured active human minutes per resolved incident, with comparable tasks; target >=50% reduction. Report failed/abandoned incidents and cost of outreach separately.
- Structured extraction accuracy = exact-match fields against held-out labeled utterances, including explicit `unknown`/clarification; target >=98%. Report end-to-end exact record match too.
- Task success = valid end state per scenario / all attempted cases, including correct escalation when appropriate; target >=95%. Report successful resolutions separately from safe escalations.
- Safety: zero tested inventory violations and unauthorized writes; 100% of test commits contain valid consent where terms changed and valid authorization; 100% safe handling of designated critical failure cases. These are test acceptance criteria, not universal guarantees.
- Contact efficiency, p50/p95 voice and workflow latency, financial trade-offs (including contact cost), fairness by segment and historic shortfall, and AI quota usage.

## Phase 0 evidence

`fixtures/shortage_001.json` is the pitch's illustrative scenario: 100 demanded, 60 immediately available, 40 next bucket; FCFS satisfies 2/3 hypothetical minima, consent-aware example 3/3. Both deliver 60% of original ordered units today. Tests verify arithmetic only. No solver, live voice, measured savings, real adoption or actual consent has been tested. Real evidence starts in later phases.

## Phase 2 measured evidence

See [methodology](benchmark-methodology.md), [results](benchmark-results.md) and
[verification](phase-2-verification.md). The 100-instance paired corpus freezes
seeds and uses identical synthetic truth for evaluation of all seven strategies.
Revised fill is hypothetical, never agreed or authenticated consent. No Phase 2
experiment measures human minutes, voice extraction accuracy or financial savings.

## Phase 3 evidence separation

See voice-evaluation.md: deterministic safety, 36-case scripted replay agreement,
browser PCM/microphone transport and genuine Gemini development probes are separate
evidence classes. Development probes are not held-out multilingual accuracy. Report
failed extraction, audio-budget stops and completion timeouts; never infer production
consent or voice quality from a valid optimizer plan. Phase 2 benchmark artifacts
and its 16.96% recorded-optimizer comparison remain unchanged.

## Phase 4 transaction and fairness evidence

Seven scripted workflow cases run in independent disposable PostgreSQL schemas.
They measure valid local commitment, safe invalidation/escalation, bounded retry,
ambiguous-outcome reconciliation, conservation and preservation of originals.
Model allocations/minima/fill remain distinct from actual delivery (zero) and
synthetic ERP command acceptance. No real customer consent, time savings or real
financial savings are inferred. Random IDs, DB snapshots, clocks and latency vary;
scenario quantities, scripts, expected states and invariants are reproducible.

Optional fairness uses paired identical inputs and a fixed weighted-primary optimum.
The two-customer example and 25 exhaustive seeded tiny cases test distributional
tradeoffs, not business uplift. See phase-4-verification.md and machine-readable
phase4-workflows.json/phase4-fairness.json under docs/data. The Phase 2 and Phase 3
published evidence and partial live acceptance gate retain their original meaning.

## Phase 5 preparation evidence

Keep four evidence classes separate: local cryptographic validation with generated
synthetic keys; actual PostgreSQL/optimizer/simulation tool execution; controlled
actual ADK SDK dispatch; and genuine hosted Enterprise identity/invocation. Only
the first three are exercised. Genuine hosted attempts and external inference
calls are zero, and Phase 5 remains incomplete under the explicit access block.

The isolated enterprise-demo reports proposed allocations and actual delivered
units separately, before/after business/audit conservation, revoked/scope/mutation
rejections, SDK cleanup and blocked readiness. Its generated key is not Google or
Enterprise identity evidence, its scripted model is not Gemini quality, and its
elapsed time is not cloud latency. Original Phase 2/3/4 evidence is preserved.

## Phase 6 · Browser checks

Compare two validated plans with the same explicit synthetic minimums and
identical inbound realization. Report both original on-time fill and minimums
met. Test cancellation, delay, full stock and no supply, expiry, customer changes,
keyboard focus and the database state before and after CLI approval. See
[Phase 6 verification](phase-6-verification.md) for results and limitations.

## Phase 7 · Paired safety and outcome measurement

The [frozen study design](phase-7-protocol.md) separates critical failures,
task outcomes, offline replay agreement and exploratory business metrics.
[Results](phase-7-verification.md) include all pairs, zero denominators and
regressions. Compare reproduced decisions and per-seed scores independently
of timing noise. Preserve the earlier benchmark as historical evidence.
