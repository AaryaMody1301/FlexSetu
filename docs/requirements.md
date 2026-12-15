# Requirements and phase gates

## Problem and scope

Operations teams face missing inventory and incomplete information about what customers can accept. FlexSetu complements existing order systems: it chooses which customer constraints to discover, collects explicit agreement, optimizes recovery, executes only authorized changes, then monitors them. Initial audience: industrial distributors and SME manufacturers. The showcase is synthetic; a real ERP connection or customer pilot is not claimed.

Core path: detect shortage -> estimate impact -> select question/customer -> negotiate via voice -> read back terms -> validate consent -> solve and simulate -> authorized manager approval -> atomic commit -> reconcile/monitor -> replan or escalate.

## Phase gates

| Phase | Deliverable and exit criteria |
|---|---|
| 0 | Runnable local service; external modes fail closed; fixture arithmetic tests; architecture, domain contracts, security/cost policy, evaluation plan; local commit. Remote publication tracked separately. |
| 1 | Implemented: PostgreSQL schema and synthetic inventory/orders/revisions, with consent storage left empty; strict importer; internal inventory holds, audit/history, stock and order limits, version/idempotency/concurrency tests. No external AI or public write endpoints. See `phase-1-verification.md`. |
| 2 | Implemented v0.2.0: bounded CP-SAT, independent validation, consistent read-only snapshots, fair baselines, synthetic targeting, SimPy events, CLI/calculation APIs and 100-scenario evidence. Five solver statuses and PostgreSQL regression tests verified; see phase-2-verification.md. No consent/approval/execution or external inference. |
| 3 | Implemented v0.3.0: ADK bidi/native-audio adapter, local PCM browser/text interface, scoped deterministic read-back/session confirmations and temporary overlays; bounded offline/eligible developer_free modes. Offline/browser/SDK gates pass; genuine English input/output and extraction observed, full live completion remains partial. See phase-3-verification.md. No production consent or business execution. |
| 4 | Implemented v0.4.0: scoped local credential authentication, exact durable consent/version/revocation, manager approval, opt-in minimax fairness, locked stock/supply revalidation, atomic local holds/revisions/outbox, bounded simulated ERP reconciliation and stale replanning/escalation. Real PostgreSQL concurrency and failure cases verified; see phase-4-verification.md. Production identity/ERP, automatic postcommit compensation and repeat execution of committed orders remain absent. |
| 5 | **Hosted milestone blocked:** operator confirms no sponsored Enterprise access. v0.5.0.dev1 implements local pinned-identity/incident bindings, actual scoped backend tools, controlled ADK dispatch and non-executing registration artifacts. No hosted agent/app/identity ingress or Enterprise inference is verified. Exit still requires authorized sponsored app, hosted ADK agent and genuine end-user/tool evidence; see phase-5-verification.md. |
| 6 | Implemented locally in v0.6.0. React manager/customer views, incident timeline, what-if scenarios, paired plans, accessible review and authenticated CLI approval handoff. Synthetic demo only. See [Phase 6](phase-6.md). |
| 7 | Implemented locally in v0.7.0. Repeated paired benchmark, critical failure matrix, exact revision evidence and offline replay. Require zero observed constraint violations or unauthorized writes. See [evidence and limitations](phase-7-verification.md). |
| 8 | Local v0.8.0 kit, reproducibility checks, technical guide, demo, pitch, submission and build post drafts. See [Phase 8](phase-8.md). No hosting, public post or organizer submission. |

Initial end-to-end story is one SKU, one warehouse and three customers. Then extend to multiple SKUs, warehouses, transport, substitutions and uncertainty without changing product positioning. No paid telephony or production ERP connector needed for the hackathon.
