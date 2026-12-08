# Phase 3 deterministic demonstration protocol

`voice_protocol.Conversation` owns the negotiation state independently of Gemini
or the offline provider. It accepts a trusted bounded synthetic Scenario, a
server-approved public Question catalogue and exactly one customer's order. No
database, reservation, approval or execution service is imported. There is no
production consent operation. A session confirmation is an ephemeral structured
record with `authenticated_production_consent=false` and
`authorized_for_execution=false`.

## Selection and information boundaries

The protocol invokes the existing Phase 2 `rank_questions` function and selects
the highest positive, proven-benefit eligible question within its current customer
scope. A manager-side handoff suggestion identifies the next useful customer after
the current scope finishes. Shared contact/refusal history follows a trusted
server-side continuation, with total budget at most three and customer cap at most
two. Selecting a question counts as a contact even when the customer later refuses.
Already selected questions cannot be selected again. Exhausted budgets, lack of
useful questions and unresolved supply shortages remain explicit.

Provider `context()` includes only the current order, its original quantity and
deadline, recorded versus modeled preference, supported SKU/warehouse catalogue,
current question, turn and explicit scenario clock/timezone. It does not contain
other customers' order records, complete plans, hidden evaluation preferences,
synthetic answer tables, secrets or tokens. `recovery_preview()` contains only
the current customer's allocations and aggregate incident metrics. Manager-side
`snapshot()` additionally carries the handoff identifier; transports must not use
that complete manager snapshot as an unrestricted provider context.

Question outcomes remain synthetic ranking assumptions. Their distributions are
not mutated when a conversation supplies a new observation. In particular,
Phase 2 `apply_response` still rejects values outside its declared outcomes, and
the published Phase 2 benchmark remains unchanged.

## Observed-answer adaptation

`CandidateAnswer` has strict session, customer, order, question and turn IDs, one
of the five supported kinds, a strict typed value, optional aware minimum/remainder
deadlines and explicit completeness/ambiguity/conditional/refusal flags. Scope
must match before any state changes. A complete answer can propose a minimum such
as 19 even when ranking considered only 13/20/40. It is validated directly against
remaining demand, never rounded or snapped to those outcomes.

The adapter supports minimum, split, maximum-delay bucket count, an explicitly
supported warehouse and an explicitly supported SKU substitute. Unknown products,
missing routes, out-of-range values or unsupported deadline precision require
clarification. Time must equal an actual planning bucket after UTC normalization;
no nearest-bucket approximation is made. A supplied delay count that conflicts
with its supplied deadline is rejected rather than silently replaced.

For a minimum answer, an omitted remainder deadline is explicitly proposed as the
last bounded planning bucket and a partial minimum proposes split delivery. These
are visible proposed terms in the canonical read-back, not an inferred customer
agreement. They do not enter the overlay until the browser explicitly confirms
the whole exact proposal. Unsupported conditions cannot be represented as simple
preferences and therefore require clarification/escalation.

The scenario clock comes from explicit source creation timestamps bounded by the
first planning bucket, not the server's wall clock. Relative dates are interpreted
in `Asia/Kolkata` against that clock. If today or tomorrow has no unique exact
bucket, the offline parser asks for clarification. The minimum clock/deadline
distinction is tested even when the first bucket lies on a later calendar day.

## State and confirmation transitions

The normal path is:

```
CREATED → LISTENING → ANSWER_RECEIVED → READBACK_PENDING
        → CONFIRMATION_PENDING → REPLANNING → SESSION_CONFIRMED
        → next eligible question, PROPOSAL_READY or ESCALATED
```

Incomplete, ambiguous, conditional or unsupported answers enter
`CLARIFICATION_REQUIRED`. Explicit refusal enters `REFUSED` and blocks further
contacts to that customer. Interruption clears candidates/read-back state,
increments the turn ID and enters `INTERRUPTED`; callbacks from the previous turn
fail scope validation. Expiry clears pending evidence and enters `EXPIRED`.
Closing also clears pending state. Confirmation, refusal and question selection
are permitted only in their defined states.

`prepare_readback()` first adapts the observed values into a separate proposed
Scenario, runs the real optimizer and independently validates allocations. It
then builds normalized terms with original commitments, exact minimum/remainder
quantities and timestamps, SKU/warehouse, split arrangement and alternatives.
The read-back is explicitly a preference proposal rather than a delivery promise;
it discloses whether the current best-effort preview can meet this customer's
minimum. Further conversations may still be necessary to remove the shortage.

English, Hindi, Gujarati and Marathi use deterministic canonical question/read-back
templates. Hinglish and Gujarati-English sessions retain the exact English
canonical display; the optional live provider can converse naturally in the
selected language. All templates retain numeric quantities, identifiers, ISO
timestamps including `+05:30`, and the absence of execution/production-consent
authority. This is not a measured translation-quality claim.

The canonical SHA-256 covers normalized terms including session/customer/order,
question/turn, proposal version, source snapshot/input hash and exact values.
A separate browser read-back acknowledgement must match hash and turn. Only then
can `confirm(..., source="browser")` accept an exact matching session/customer/
order/turn/version/hash tuple. Provider text, speech, callbacks and tools cannot
acknowledge or confirm. Silence, “yes”, ambiguous agreement and reconnection do
not confirm anything. Spoken confirmation is deliberately not an authorization
path in this phase.

Corrections before confirmation invalidate the previous read-back and hash and
require a new version/read-back. Duplicate confirmations, stale hashes, another
customer's response and interrupted turns fail closed. Confirmed terms cannot be
edited through a stale candidate or confirmation. Each accepted browser action
records minimal structured evidence and applies the preference only to the
temporary in-memory hypothetical map. It then invokes the real solver again and
independently validates the resulting non-executable proposal.

## Offline replay and verification

`parse_offline_text` is a deliberately modest deterministic parser, clearly labeled
as offline replay. It supports the frozen vocabulary of English, Hindi,
Gujarati, Marathi and code-switched examples; native digits/number words,
conservative numeric corrections and simple relative dates. Unknown wording,
alternative permissions, fractional/negative amounts and unsupported precision
request clarification. Unicode tokenization preserves Indic combining marks;
native number words are not split into isolated consonants.

The frozen multilingual corpus evaluates safe post-validation replay behavior,
not Gemini extraction or voice accuracy. Real model field accuracy, complete-record
exact match and voice latency need separate actual-provider evidence. Protocol
tests cover all five question kinds with actual Phase 2 solves/ranking, exact
scope/hash/acknowledgement, stale and duplicate events, interruption, refusal,
contact budgets, expiration, relative-date boundaries and hidden-information
separation. The two-customer demonstration obtains A=20/B=10/C=30 today through
the actual optimizer after separate exact session confirmations; it changes no
original order or inventory record and retains original on-time fill of 60%.

State and evidence are process-local and expire with the session/process; they are
not a durable consent ledger, authorization audit, daily billing cap or Phase 4
approval workflow. Provider and transport usage limits are documented separately.
