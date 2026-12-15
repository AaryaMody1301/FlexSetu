# FlexSetu

**Build with Google Gemini · PS 02 — Voice-Driven Agentic Workflow Automation**

## One sentence

FlexSetu helps a distributor decide whom to ask about a shortage, check the exact delivery terms and propose a feasible allocation before a manager acts.

## The problem

An industrial distributor owes 100 bearings today but has only 60. Shipping the first two orders in sequence leaves a third customer with nothing. The order book tells the planner what each customer ordered. It rarely says how many units would keep a line running until tomorrow.

## What we built

FlexSetu scores possible customer questions by re-solving the shortage under different answers and subtracting a modeled contact cost. The conversation workflow asks for the customer's minimum, catches ambiguous quantities, and reads back quantities, dates and split terms. A confirmed demo answer changes a temporary scenario. The planner can inspect the proposed shipments and cancel a truck in simulation to expose any remaining shortage.

We separate those conversations from authority. In a dedicated PostgreSQL demonstration, a customer authenticates and accepts exact terms, a manager approves the specific plan, and the backend checks current stock, versions and expiry under lock. The transaction records holds and revisions while preserving the original orders. An outbox handles simulated ERP acceptance, retry, uncertain outcomes and escalation.

## How Gemini fits

The optional Gemini Live adapter uses Google ADK bidirectional streaming and structured tool calls. The model can interpret an utterance and ask a deterministic tool to check a candidate. It cannot confirm consent, approve a revision or write inventory. In three bounded development probes we observed English input transcription, structured extraction and audio output. We did not establish clean completion of the entire live conversation.

The judge kit deliberately uses offline typed replay. The same local conversation protocol performs read-back and temporary confirmation. The independently selectable manager workspace illustrates the same fixture. Neither view authenticates a real customer. There is no hosted Gemini Enterprise instance or production ERP connection.

## What we measured

In the illustrative shortage, A and B indicate they need 20 and 10 today. C still needs 30. The solver proposes 20/10/30 instead of the 40/20/0 first-come allocation. Both achieve 60% original on-time fill. Three customer minimums are met instead of two.

In a separate frozen study, 140 synthetic scenarios covered 14 families and seven policies. FlexSetu reduced aggregate weighted unmet minimum by **12.21%** on the 127 cases with nonzero recorded-optimizer loss. The other 13 tied. This fell short of the 20% target. Priority-only outreach achieved a lower total loss than our question scorer. FlexSetu recovered 20 cases and escalated 120. No tested proposal violated the checked constraints.

The seven scripted database workflows reached their expected states, including safe invalidation and escalation. These are local tests. We have no evidence of customer adoption, financial savings, human time saved or held-out voice accuracy.

## What we would test next

Pre-register a fresh comparison of priority targeting and question scoring under the same contact limits. Measure the effects of refusal rates and answer assumptions. Verify full live turn completion separately under an authorized quota before claiming a hands-free workflow.

## Technical stack and evidence

Python, FastAPI, Pydantic, PostgreSQL, Psycopg, OR-Tools CP-SAT, SimPy, React and TypeScript, with optional Google ADK and Google Gen AI SDKs.

- [Source repository](https://github.com/AaryaMody1301/FlexSetu)
- [Local release and architecture](../docs/phase-8.md)
- [Walkthrough](walkthrough.md) and [editable slide source](pitch.html)
- [Phase 7 measurements](../docs/phase-7-verification.md)
- [Live probe evidence](../docs/phase-3-verification.md)
- [Authorization and transaction design](../docs/recovery-transactions.md)
