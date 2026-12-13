# Phase 6 · Local recovery workspace

FlexSetu 0.6.0 serves an offline React and TypeScript interface from the same
FastAPI process as the planning service. The workspace uses the three-customer
synthetic shortage. A manager can also open an exported local workflow proposal.
Sponsored Enterprise hosting stays disabled. Live voice acceptance remains partial.

## Run the workspace

From the repository root with Python 3.12, uv, Node.js 22+ and npm installed.
Installation uses public package registries. Running the demo requires neither a
database nor an API key. Use a clean shell with no live provider settings.

Linux

```bash
export FLEXSETU_MODE=offline
uv sync --frozen --extra dev
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
uv run --frozen --extra dev python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8765 --ws-max-size 16384 --ws-max-queue 16
```

Windows PowerShell

```powershell
$env:FLEXSETU_MODE = "offline"
uv sync --frozen --extra dev
npm.cmd --prefix frontend ci --ignore-scripts
npm.cmd --prefix frontend run build
uv run --frozen --extra dev python -m uvicorn flexsetu.main:app --host 127.0.0.1 --port 8765 --ws-max-size 16384 --ws-max-queue 16
```

Open [the workspace](http://127.0.0.1:8765/). Rebuild after editing frontend
sources and before running `uv build`. The generated bundle is ignored by Git.
An unbuilt source checkout reports HTTP 503 on the workspace root with build
instructions. Other API and voice operations remain available. Wheels built
after the frontend build include the static files. No Node server runs.

## Walk through an incident

1. **Overview** shows the 1 December 2026 scenario clock. Today and tomorrow
   refer to its two 18:00 UTC buckets. The public illustrative assumptions are
   A20/B10/C30, with splits allowed. These are editable synthetic inputs.
2. **Compare plans** shows the validated optimizer and FCFS proposals under the
   same information and disruption. Each bar spans one customer's order. The
   colored segments and text report simulated arrivals. See solver evidence
   for status, shared input fingerprint, rationale and risks.
3. **What-if scenario** accepts 0–100 units of each supply, minimums bounded by
   order size, per-order split restrictions and optional minimax fairness.
   Choosing cancellation or delay changes the simulation after the proposals
   are created. Try cancelling the truck. Both original plans relied on 40
   tomorrow units, and the missing 40 remain visible. The timeline follows
   SimPy event order and distinguishes departure from delivery. Reset demo
   restores the original assumptions.
4. **Customer view** lets a local demonstrator select an order, edit a minimum
   and split policy, review the values and apply them to the simulation.
   Changing an answer invalidates the read-back. The separate voice/text link
   preselects that participant in the existing original demo. Starting the
   session is explicit. No settings or confirmations move between the demos.
5. **Approval review** handles only the separate file workflow below. Neither
   running a scenario nor switching views creates a stored proposal.

The role selector changes presentation only. All data are synthetic and the
local browser can see the demo dataset. This is unsuitable for public hosting,
customer isolation or real identity proofing. Reloading clears scenario changes.

## Review a stored proposal

Use the [Phase 4 setup](phase-4.md) for an explicitly migrated loopback database,
future-dated synthetic orders, separate authenticated planner and manager, and
exact customer consent for every affected order. Use the plan hash returned by
the trusted planner CLI. The overview's input fingerprint cannot replace it.
Missing or stale consents block export. Work outside Git with private files.

Linux example, using environment variables for paths and the trusted plan hash

```bash
umask 077
uv run --frozen --extra dev python -m flexsetu workflow-review "$PLAN_HASH" --credential-file "$MANAGER_FILE" > "$PRIVATE_DIR/review.json"
# Open review.json in Approval review. Inspect all terms and download reviewed.json.
uv run --frozen --extra dev python -m flexsetu workflow-approve-reviewed "$REVIEWED_FILE" --plan-hash "$PLAN_HASH" --credential-file "$MANAGER_FILE"
```

PowerShell 7 example, with a private directory and equivalent environment variables

```powershell
uv run --frozen --extra dev python -m flexsetu workflow-review $env:PLAN_HASH --credential-file $env:MANAGER_FILE | Set-Content -Encoding utf8NoBOM "$env:PRIVATE_DIR/review.json"
# Inspect and download as above. Only run the next command to approve.
uv run --frozen --extra dev python -m flexsetu workflow-approve-reviewed $env:REVIEWED_FILE --plan-hash $env:PLAN_HASH --credential-file $env:MANAGER_FILE
```

Keep the exported and downloaded files private. Delete them after use.
Never open the credential file in the browser. The browser checks basic shape
and expiry using its own clock and cannot verify the manager seal. Only the
explicit final command authorizes approval. It verifies the expected plan hash,
authenticates the same manager and checks the packet seal. Phase 4 rechecks
the database clock, plan, current consent, stock and order versions. Repeating
the exact approved request returns its historical result. Execution still
requires a separate authenticated commit. No new mutation endpoint exists.

For an automated demonstration use `npm --prefix frontend test` with a dedicated
test database as described in [verification](phase-6-verification.md).
