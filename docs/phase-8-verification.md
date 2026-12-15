# Phase 8 verification · Local release candidate

[PR #8](https://github.com/AaryaMody1301/FlexSetu/pull/8) merged with the
verified Phase 7 head `d189b497f36636b7b59af3f5bc7342ae40be159c`. The new
branch `phase-8-local-release-submission` started at main
`d7bd26c67725be08765b111409fcc7e38c15e8a5`.
[Merged CI](https://github.com/AaryaMody1301/FlexSetu/actions/runs/49449696574)
passed. The initial working tree was clean.

## Results

| Local check | Observed result |
|---|---|
| Merged baseline | 843 passed in 87.60 seconds |
| Phase 8 suite before archive normalization | 854 passed in 108.47 seconds, 0 failures, 0 skips, 184 PostgreSQL tests |
| Critical safety matrix | All 45 designated cases passed and matched the Phase 7 evidence |
| Frozen study replay | 140/140 repeated trials, 7/7 database workflows and 36/36 text records matched. All 980 CSV rows and the non-timing decision digest matched the published study |
| Console replay | Both plans filled 60% on time. Minimums met were 2/3 and 3/3. The cancellation left 40 unfilled. Refusal escalated without confirmation |
| Isolated installation | The first kit installed 26 packages including FlexSetu with hash checks. The workspace and voice lab ran without the optional Google SDKs or a database |
| Reproducibility | Two independent kit builds of the same source commit produced byte-identical ZIPs under the same toolchain |
| Frontend | TypeScript build, seven axe scans, disruption cases and PostgreSQL manager review through CLI approval passed without executing the proposal |
| Voice and audio | 16 Chromium voice checks and 16 audio checks passed. No inference calls |
| Presentation | Seven PDF pages checked for clipping. The captioned walkthrough uses offline browser captures, 917 frames over 91.7 seconds |
| Dependency checks | npm audit and pip-audit 2.9.0 reported no known vulnerabilities in the tested graphs. The latter checked 63 applicable Python packages |

Python 3.12.14, uv 0.13.9, PostgreSQL 16.2 on loopback port 55432, Node 24.22.3,
npm 11.19.1 and Chromium 156 on Linux. Both suites had the previous three
warnings from Starlette/httpx, AnyIO and the intentional invalid preference
test. No runtime dependency was added. The kit build constrains the existing
setuptools backend to 84.2.1. The optional video used local FFmpeg 7.1.5.
Windows commands are provided but were not executed.

## Reproduction and negative cases

Use the [Phase 7 setup and gate](phase-7.md#reproduce-the-checks) on the
Phase 8 branch, with fresh output paths. Follow the [local kit guide](phase-8.md)
for the launch, ZIP and PDF commands. The two-build check uses the same checkout.

```bash
python scripts/release.py --output artifacts/first
python scripts/release.py --output artifacts/second
cmp artifacts/first/FlexSetu-0.8.0-local.zip artifacts/second/FlexSetu-0.8.0-local.zip
uv build
npm --prefix frontend test
node tests/browser/audio-unit.mjs
FLEXSETU_PLAYWRIGHT_MODULE="$PWD/frontend/node_modules/playwright/index.mjs" FLEXSETU_TEST_PYTHON="$PWD/.venv/bin/python" node tests/browser/voice-browser.mjs
npm --prefix frontend audit
uv export --frozen --extra dev --extra live --no-emit-project --no-hashes -o artifacts/requirements.txt
uvx --from pip-audit==2.9.0 pip-audit --disable-pip --no-deps -r artifacts/requirements.txt
git diff --check origin/main
```

The first console run rejected the conversation's shorter solver limits as
a scenario mismatch. The checker now compares the underlying fixture separately
from the temporary preferences and conversation configuration. It verifies
the digest on structured confirmation terms. The read-back shown to people
is plain text. Corrupting a confirmed quantity, original demand, refusal,
authority flag or shipment fails the negative controls. Access logging alone
did not silence Uvicorn WebSocket connection paths, so the showcase now uses
warning-level server logs. The launcher rejects a configured application
database or missing bundle. Kit tests cover changed or missing files, unexpected
manifest entries and inherited settings.

The earlier Phase 7 metrics describe a synthetic corpus. The live conversation
and hosted Enterprise gaps remain open. No new API key, external inference,
real customer data, real ERP transaction, public deployment, organizer entry,
production release or personal expenditure was involved.


### Wheel permissions

The first CI build passed but its ZIP checksum differed from the local one.
Rebuilding under a 022 creation mask reproduced the CI digest. Comparing every
wheel member against the 077 build found identical bytes and different Unix
permission metadata. The kit builder now gives its non-executable wheel entries
a consistent mode without changing permissions on the checkout or the user's
files. All five release tests passed locally after the fix. The extra test
compares both modes and checks the file contents. The complete run and ZIP
hash for the final revision are recorded in [PR #9](https://github.com/AaryaMody1301/FlexSetu/pull/9).
To reproduce on Linux, run the two builds above with different masks.

```bash
(umask 077 && python scripts/release.py --output artifacts/private)
(umask 022 && python scripts/release.py --output artifacts/standard)
cmp artifacts/private/FlexSetu-0.8.0-local.zip artifacts/standard/FlexSetu-0.8.0-local.zip
```
