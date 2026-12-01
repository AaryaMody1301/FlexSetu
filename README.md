# FlexSetu

**Voice-driven, consent-aware supply chain recovery.**  
Build with Google Gemini | PS 02: Voice-Driven Agentic Workflow Automation

FlexSetu discovers missing customer flexibility through multilingual conversations, turns confirmed terms into operational constraints, and selects a feasible recovery plan before any authorized transaction. A subsequent disruption triggers revalidation and a new plan, not silent changes to promises.

## Phase 0 status

This is a local-first starter, not the full prototype. It contains a runnable read-only FastAPI foundation, fail-closed configuration, a synthetic scenario, regression tests, implementation requirements, architecture decisions, evaluation protocol and a cost policy. It does not call Gemini or write inventory, and it does not claim a completed Enterprise integration.

## Quick start (Windows PowerShell)

Use Python 3.11-3.13 for this phase; 3.12 is the proposed common baseline for future dependencies. Actual verification was on Python 3.13.5. Commands assume you opened the extracted project root in VS Code.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8000
```

If Python 3.12 is not installed, choose an installed supported Python version. On Linux/macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest
.venv/bin/python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/docs`, `http://127.0.0.1:8000/healthz` or `http://127.0.0.1:8000/v1/capabilities`. No API key, cloud account, billing, database service or paid tools are needed. Package installation may need network access; the application and tests run locally afterward. Direct dependencies are pinned; a fully resolved cross-platform lockfile is deferred until dependencies for the next phase are selected and tested.

## Project documents

- [Requirements and phase gates](docs/requirements.md)
- [Architecture and decisions](docs/architecture.md)
- [Domain and tool contracts](docs/contracts.md)
- [Evaluation protocol](docs/evaluation.md)
- [Zero-spend and security policy](docs/cost-security.md)
- [Official technical references](docs/references.md)
- [Next phase implementation brief](docs/phase-1.md)

## Repository publication

The archive contains source files, not a remote repository. Create an empty **private** GitHub repository named `FlexSetu` if none exists. From the extracted root, if it is not already under Git:

```bash
git init -b main
git add .
git commit -m "chore: establish FlexSetu phase 0 foundation"
```

Then connect the actual GitHub remote and push. Do not make it public or add a license until ownership, team and hackathon disclosure requirements are settled. No paid service or deployment is enabled by this starter.
