# Phase 6 verification · 13 December 2026

Base `3cea367f131bff829417a33e18aa38c707d17880` on main included merged PR #5.
[Base CI](https://github.com/AaryaMody1301/FlexSetu/actions/runs/48980011566) passed.
The working tree was clean. Work proceeded on `phase-6-recovery-workspace`.

| Check | Measured result |
|---|---|
| Merged baseline | 796 passed, 3 warnings in 93.61 s |
| Final local suite | 806 passed including 183 PostgreSQL cases, 0 failed, 0 skipped, 3 warnings in 107.04 s |
| React application | TypeScript and production build passed after clean npm install |
| Browser accessibility | 7 axe scans with no violations in the selected WCAG 2.0 and 2.1 A/AA rules |
| Legacy offline browser and audio | 16 Chromium and 16 audio checks passed |
| Packaging | Source and wheel built. Installed wheel served the React demo on loopback without optional Google SDKs |
| Advisory checks | npm audit found zero known vulnerabilities. pip-audit 2.9.0 found none across 63 applicable locked packages |

Python 3.12, Linux, PostgreSQL 16 on loopback, Node 24.22.3 and npm 11.19.1.
The warnings involve Starlette/httpx, the AnyIO portal alias and an intentional
invalid-preference regression. No warning suppression. No dependency graph
changes in uv.lock beyond the project version.

## Reproduce

Start with [workspace setup](phase-6.md) and the dedicated loopback PostgreSQL
test database in README. Use Chromium or Chrome installed locally. On Windows
use npm.cmd, set environment variables with PowerShell, and use the equivalent
.venv/Scripts/python.exe path. Windows and macOS were not executed.

```bash
export FLEXSETU_MODE=offline
export FLEXSETU_TEST_DATABASE_URL=postgresql://flexsetu@127.0.0.1:5432/flexsetu_test
uv lock --check
uv sync --frozen --extra dev --extra live
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
uv run --frozen --extra dev --extra live python -m pytest --require-postgres
npm --prefix frontend test
node tests/browser/audio-unit.mjs
FLEXSETU_PLAYWRIGHT_MODULE="$PWD/frontend/node_modules/playwright/index.mjs" FLEXSETU_TEST_PYTHON="$PWD/.venv/bin/python" node tests/browser/voice-browser.mjs
npm --prefix frontend audit
uv build
git diff --check origin/main
```

The browser harness creates a unique disposable schema and a synthetic proposal
with scripted exact consents. It exercises the actual CLI using an isolated schema
in place of public. A fresh Uvicorn process serves the workspace without a DB
URL. Chromium imports the review, checks the acknowledgment gate and downloads a
request. The harness verifies an unchanged pending state, then authenticates the
approval via CLI. The exact proposal was approved and no stock was reserved.
Tests reject wrong roles, swapped managers, changed quantities, wrong expected
hash, absent review flag and missing or revoked consent. Replaying an approved
request returns its original result.

The [installed wheel screenshot](data/phase6-workspace.png) shows the optimizer
arrivals A20/B10/C30 and three modeled minimums met. FCFS gives A40/B20/C0 and
two minimums. Both deliver 60% by the original deadline in simulation. Cancellation
leaves 40 units unfilled. Zero initial stock and delayed supply leave 100 unfilled.
Full initial stock yields 100% on-time fill. These are synthetic outcomes only.

Browser checks cover overview, dialog, comparison, timeline, mobile overview,
customer and manager review. Also checked focus restoration, form bounds,
preference read-back invalidation, original voice participant selection, invalid
results, retry, expired files and same-origin requests. All views fit widths
320, 375, 768, 821, 1024 and 1350 in Chromium. Automated checks cannot establish
full accessibility or replace assistive technology testing.

During development, narrowed the bundler's external path to the font so checkout
paths under /workspace could not exclude React. Corrected focus restoration on
dialog close and selected labeled controls by accessible role in browser tests.
The independent expected plan hash prevents substituting a different valid export.

Runtime uses React and React DOM 19.3.1 (MIT), lucide-react 1.91.0 (ISC with
included notices), Inter via Fontsource 5.2.8 (OFL). Build/test dependencies
include TypeScript 6.0.3, esbuild 0.28.2, Playwright 1.58.2, axe-core 4.14.1 and
React type definitions. The lockfile pins transitive dependencies. The bundle
includes licenses at /workspace/licenses.txt. Advisory scans are point-in-time
coverage only. No real data, provider requests, cloud deployment or billing.
Hosted Enterprise remains blocked and full live conversation verification partial.
