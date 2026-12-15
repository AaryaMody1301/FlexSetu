# Phase 8 · Local release and submission kit

The local version is 0.8.0. It runs the synthetic shortage through the packaged
conversation, optimizer and simulation code. The [submission folder](../submission/README.md)
contains an editable deck, entry, build post and walkthrough. External posting,
organizer submission, tagging a production release and deployment are separate
actions. No hosted resources are needed.

## Fastest path from source

Use Python 3.12, uv 0.13.9 and a current browser. A console-only replay needs
neither Node nor PostgreSQL. Building the browser interface requires Node.js
22+ and npm. Start from the repository root. Before merge, use
`git switch phase-8-local-release-submission` in a fresh clone.

Linux

```bash
export FLEXSETU_MODE=offline
unset FLEXSETU_DATABASE_URL
uv run --frozen python -m flexsetu showcase
npm --prefix frontend ci --ignore-scripts --no-audit
npm --prefix frontend run build
uv run --frozen python -m flexsetu showcase --serve
```

Windows PowerShell

```powershell
$env:FLEXSETU_MODE = "offline"
Remove-Item Env:FLEXSETU_DATABASE_URL -ErrorAction SilentlyContinue
uv run --frozen python -m flexsetu showcase
npm.cmd --prefix frontend ci --ignore-scripts --no-audit
npm.cmd --prefix frontend run build
uv run --frozen python -m flexsetu showcase --serve
```

Use [the manager workspace](http://127.0.0.1:8765/) and
[the conversation lab](http://127.0.0.1:8765/voice) with the
[two-minute walkthrough](../submission/walkthrough.md). Stop with Ctrl+C.
The CLI never opens a browser or requests microphone access. Use `showcase --json`
for a machine-readable replay. A busy port, an application database setting or
missing frontend files prevent serving. The text replay works without the UI.
Health and capabilities should show offline mode with no external calls or
business mutations. A database readiness check returns 503 by design here.

## What runs

```mermaid
flowchart LR
    F[Two packaged fixtures] --> V[Scripted A and B turns]
    V --> R[Read-back and session confirmation]
    R --> S[Temporary scenario]
    S --> C[CP-SAT]
    S --> B[First come]
    C --> T[Validation and SimPy]
    B --> T
    T --> O[Modeled arrivals and shortfalls]
    C --> D[Cancel truck after planning]
    D --> T
    F --> N[Separate refusal]
    N --> E[Escalate without confirmation]
```

A and B provide temporary minimums of 20 and 10. C has no override and keeps
its full requirement of 30. The showcase checks the read-back digest, original
scenario and confirmation scope. Both policies use the same model inputs and
the conversation's bounded solver settings. The proposal is re-simulated
with its future supply cancelled. Results count arrivals at the original
deadline and expose unmet quantities at the end of the second bucket.

| Case | A, B, C today | Minimums met | Original fill | Unfilled at horizon | Expected outcome |
|---|---|---:|---:|---:|---|
| First come | 40, 20, 0 | 2/3 | 60% | 0 | Escalate for missed minimum |
| Proposed recovery | 20, 10, 30 | 3/3 | 60% | 0 | Modeled recovery |
| Same proposal after cancellation | 20, 10, 30 | 3/3 | 60% | 40 | Escalate for missing supply |

The CLI, voice page and manager workspace have independent in-memory state.
The refusal is a separate conversation. No demo confirmation becomes a database
consent. To exercise authorization, run the [Phase 4 scripts](phase-4.md) in
an explicitly isolated PostgreSQL test database. See the [system architecture](architecture.md)
and [transaction boundaries](recovery-transactions.md).

## Build the distributable ZIP

Use a reviewed commit in a trusted Git clone. Run the following from the source
root with Python 3.12 on PATH. Choose new output folders on subsequent runs.

Linux

```bash
python scripts/release.py --output artifacts/kit
(cd artifacts/kit && sha256sum --check FlexSetu-0.8.0-local.zip.sha256)
python -m zipfile -e artifacts/kit/FlexSetu-0.8.0-local.zip artifacts/unpacked
python artifacts/unpacked/start.py --verify
python artifacts/unpacked/start.py --check
python artifacts/unpacked/start.py
```

Windows PowerShell

```powershell
py -3.12 scripts/release.py --output artifacts/kit
$zip = "artifacts/kit/FlexSetu-0.8.0-local.zip"
$expected = (Get-Content "$zip.sha256" -Raw).Split(" ")[0]
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected) { throw "Checksum mismatch" }
py -3.12 -m zipfile -e $zip artifacts/unpacked
py -3.12 artifacts/unpacked/start.py --verify
py -3.12 artifacts/unpacked/start.py --check
py -3.12 artifacts/unpacked/start.py
```

The builder archives HEAD in a new temporary directory. It ignores uncommitted
changes, uses npm's lock and the frozen uv dependency graph, builds assets and
a wheel with setuptools 84.2.1, and exports hashed runtime requirements.
No optional live SDKs or developer tools are required in the kit. A manifest
binds file hashes to the source commit. ZIP order, metadata and wheel build
epoch are fixed. Byte reproducibility is tested on the same Linux toolchain.
A different Git commit changes the manifest. No cross-platform binary identity
or publisher signature is claimed.

Distribute the ZIP and provide its SHA-256 separately. Verify trusted provenance
before running scripts. The launcher strips application, Python, Google and
PostgreSQL settings from child processes, forces offline mode, and uses uv
with binary distributions and hash checking for first installation. Network
access to package registries or a warm cache is needed for setup. Later
launches use the existing local environment. The [kit guide](../submission/START.md)
covers troubleshooting. The plain source distribution includes the scripts
for inspection, but the kit builder itself requires Git history.

## Export the presentation

Open the standalone HTML locally or export a PDF with the existing frontend
Playwright installation and a local Chromium. First run the npm setup above.
Use a new file name. On platforms without a detected system binary, Playwright
needs its compatible Chromium already installed.

```bash
node frontend/pitch.mjs FlexSetu-Pitch.pdf
```

The exporter checks seven pages and layout overflow in offline print mode.
The editable HTML carries no remote assets. The separate captioned video
uses a timed sequence of real browser captures from the offline kit. It
contains no recorded customer or provider audio. Use the walkthrough to
present the interactive path independently.

## Acceptance

See [verification](phase-8-verification.md), [Phase 7 study](phase-7-verification.md)
and [live probe limits](phase-3-verification.md). The 20% relative reduction,
held-out model accuracy and human effort targets remain open. Hosted Enterprise
access is unavailable. The offline delivery cannot prove eligibility under
any organizer rule requiring a hosted application.
