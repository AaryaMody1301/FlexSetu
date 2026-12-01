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
