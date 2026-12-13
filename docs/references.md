# References

Technical references reviewed 1 December 2026; availability and prices may change. The proposal and its targets are our own design, not source-verified performance claims.

- Build with Google Gemini: https://build-with-gemini.yourstory.com/ and https://hack2skill.com/event/buildwithgemini/ (challenge and submission context).
- Gemini Developer API pricing: https://ai.google.dev/gemini-api/docs/pricing (limited free models; free-tier data use; verify the project and model before use).
- Google ADK: https://github.com/google/adk-python (open-source orchestration framework; select and test a compatible version in Phase 3).
- Gemini Enterprise custom ADK registration: https://docs.cloud.google.com/gemini/enterprise/docs/register-and-manage-an-adk-agent (hosted Agent Runtime agent, Enterprise admin permissions, existing Enterprise app and license-dependent creation quota).
- Google OR-Tools CP-SAT: https://developers.google.com/optimization/cp/cp_solver (integer modeling, solution status).
- Planned libraries: https://fastapi.tiangolo.com/, https://www.postgresql.org/, https://duckdb.org/, https://simpy.readthedocs.io/, https://react.dev/.

Phase 1 implementation references reviewed 1 December 2026:

- PostgreSQL constraints: https://www.postgresql.org/docs/current/ddl-constraints.html
- Row locks and lock ordering: https://www.postgresql.org/docs/current/explicit-locking.html
- Psycopg transaction contexts: https://www.psycopg.org/psycopg3/docs/basic/transactions.html
- Parameterized SQL: https://www.psycopg.org/psycopg3/docs/basic/params.html
- GitHub standard public-repository runner billing: https://docs.github.com/en/actions/concepts/billing-and-usage
- Official Actions: https://github.com/actions/checkout and https://github.com/actions/setup-python
- Test-only rootless PostgreSQL packaging: https://pypi.org/project/pgserver/ and https://github.com/orm011/pgserver/blob/main/pgbuild/Makefile (not an application dependency).

Phase 2 official references reviewed 2 December 2026:

- CP-SAT statuses/integer constraints: https://developers.google.com/optimization/cp/cp_solver
- OR-Tools source and Apache 2.0 license: https://github.com/google/or-tools
- Official Python distribution/version/wheels: https://pypi.org/project/ortools/9.15.6755/ (Python >=3.9; verified wheels for project Python 3.11–3.13).
- SimPy processes and MIT license: https://simpy.readthedocs.io/en/latest/ and https://pypi.org/project/simpy/4.1.2/ (Python >=3.8).
- SimPy stopping behavior: https://simpy.readthedocs.io/en/latest/topical_guides/environments.html
- uv locked/frozen synchronization: https://docs.astral.sh/uv/concepts/projects/sync/
- PostgreSQL consistent snapshots: https://www.postgresql.org/docs/current/transaction-iso.html
- FastAPI compatibility/release notes: https://fastapi.tiangolo.com/release-notes/
- Starlette advisories: https://github.com/Kludex/starlette/security/advisories
- pytest maintenance/security: https://docs.pytest.org/en/stable/changelog.html
- Free dependency advisory audit: https://github.com/pypa/pip-audit

Only OR-Tools and SimPy were added as application capabilities. Their required
transitive packages include NumPy, pandas, protobuf, absl-py and immutabledict;
standard Python handles supporting metrics/reports. Security-driven FastAPI,
Starlette and pytest updates are explained in phase-2-verification.md.

Phase 3 official references reviewed 2 December 2026:

- Pricing/eligible tiers: https://ai.google.dev/gemini-api/docs/pricing/
- Project quota: https://ai.google.dev/gemini-api/docs/rate-limits
- Live overview/formats: https://ai.google.dev/gemini-api/docs/live
- Live tool use: https://aistudio.google.com/docs/live-api/tools
- Session lifecycle: https://aistudio.google.com/docs/live-api/session-management
- ADK streaming: https://google.github.io/adk-docs/streaming/
- ADK source/license: https://github.com/google/adk-python
- Official examples: https://github.com/google-gemini/gemini-live-api-examples
- ADK2.15.1 distribution: https://pypi.org/project/google-adk/2.15.1/
- GenAI2.34.0 distribution: https://pypi.org/project/google-genai/2.34.0/
- Playwright microphone permissions: https://playwright.dev/docs/api/class-browsercontext#browser-context-grant-permissions
- Browser AudioWorklet: https://developer.mozilla.org/en-US/docs/Web/API/AudioWorklet
- Synthetic free FFmpeg/flite audio: https://ffmpeg.org/ffmpeg-filters.html#flite

ADK and GenAI are Apache-2.0; SDK pins satisfy ADK's GenAI>=2.34,<3 constraint.
Current public model documentation lists gemini-3.8-live with native audio/tools and
a free tier. This does not establish a particular project's eligibility or billing
safety; operator attestation and bounded verification are recorded separately.

Phase 4 official references reviewed 10 December 2026:

- PostgreSQL queue row locks and SKIP LOCKED: https://www.postgresql.org/docs/current/sql-select.html
- Lock ordering/concurrency: https://www.postgresql.org/docs/current/explicit-locking.html
- Consistent transaction reads: https://www.postgresql.org/docs/current/transaction-iso.html
- Python cryptographic random tokens: https://docs.python.org/3/library/secrets.html
- Psycopg transaction/parameter behavior: https://www.psycopg.org/psycopg3/docs/basic/transactions.html

No Phase 4 application dependency was added. Fairness uses existing Apache-2.0
OR-Tools; transaction/outbox support uses existing Python/PostgreSQL/Psycopg tools.
The outbox pattern is an application design, not a claim that a database and an ERP
share one atomic transaction. Simulated ERP behavior is labeled in code and reports.

Phase 5 preparation references reviewed 11 December 2026:

- Enterprise ADK registration, roles, licensing quota, identity metadata and Model Armor boundary: https://docs.cloud.google.com/gemini/enterprise/docs/register-and-manage-an-adk-agent
- ADK Agent Runtime deployment overview (redirecting reference, no deployment executed): https://google.github.io/adk-docs/deploy/agent-engine/
- Existing installed google-auth jwt.py/id_token.py sources and ADK 2.15.1 Agent/FunctionTool/Runner/BaseLlm/session/telemetry APIs were inspected and exercised with controlled local execution.

Registration requires a maintained hosted agent, an existing Enterprise app and
license-based quota. Top-level OAuth authorization can pass an access token in
`temp:AUTH_ID`; that and supplied email are not automatically accepted as verified
OIDC identity by FlexSetu. Current docs mention additional hosted SDK/auth-provider
requirements; these are not installed or claimed functional here. No cloud SDK,
Enterprise connector, Model Armor API or hosting resource was enabled. Local
preparation reuses the existing compatible optional SDKs and free tools.

## Phase 6 browser stack

- [React](https://react.dev/) and [TypeScript](https://www.typescriptlang.org/)
- [esbuild](https://esbuild.github.io/) and [npm ci](https://docs.npmjs.com/cli/commands/npm-ci/)
- [Lucide icons](https://lucide.dev/) and [Inter](https://rsms.me/inter/)
- [Playwright](https://playwright.dev/) and [axe-core](https://github.com/dequelabs/axe-core)
- [Python HMAC](https://docs.python.org/3/library/hmac.html)
