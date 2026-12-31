# Project Evolve — Next Task

## Current milestone
M0 — Executable foundation

## Bootstrap status
The repository is initialized with the Python package, configuration, FastAPI lifecycle, asynchronous database connectivity, Alembic migration, health endpoints, tests, CI and architecture/operating documents.

## Completed
- [x] Initialize repository and product mission.
- [x] Define Python 3.12+ baseline and async-first standards.
- [x] Define modular architecture and domain boundaries.
- [x] Add configuration, structured logging, database and application lifecycle foundation.
- [x] Add initial database migration and Alembic environment/template.
- [x] Add liveness/readiness endpoints and SQLite-backed API tests.
- [x] Add PostgreSQL Docker Compose service and CI workflow.
- [x] Document architecture, technical specification, roadmap, data model, trace schema, security, testing and operations.
- [ ] Execute clean local installation and full verification.
- [ ] Resolve the initial GitHub Actions failures.
- [ ] Complete independent M0 review.

## Verification evidence and limitations
- GitHub Actions was triggered by pushes to main. Runs for commits 307e65c and dd4afd8 failed; the run for 9c75fac was cancelled; the run for ff5ea9d also failed.
- The GitHub connector returned no job steps and could not retrieve the failed job logs. The cause is therefore unknown; do not assume a source-level failure or a runner/infrastructure failure.
- A local clone could not be performed in the current execution environment because outbound DNS resolution for github.com was unavailable. No local pytest, Ruff, mypy or PostgreSQL migration result is claimed.
- The Alembic Mako template placeholder escaping was corrected in commit ff5ea9d. The newest commit still requires CI verification.

## Next actionable task: M0 verification and CI diagnosis
1. Clone the repository into a clean Python 3.12+ environment with network access.
2. Run uv sync --extra dev and commit the generated uv.lock after reviewing it.
3. Start PostgreSQL with docker compose up -d postgres.
4. Run uv run alembic upgrade head and verify the runtime_metadata table.
5. Run uv run ruff check ., uv run ruff format --check ., uv run mypy src and uv run pytest.
6. Start the API and verify /health/live and /health/ready.
7. Inspect GitHub Actions job logs for the latest failed run and determine the actual failure cause.
8. Fix verified defects, rerun all checks and update this file with exact evidence.
9. Perform an independent review of configuration, migrations, readiness, shutdown and CI.

## M0 exit criteria
- Clean installation succeeds on the supported baseline.
- PostgreSQL migration succeeds.
- Application starts and shuts down cleanly.
- Health endpoints return correct status.
- Test, lint, format and type checks pass.
- GitHub Actions passes on the supported Python matrix.
- No credentials are committed.
- Independent review has no unresolved critical/high-severity findings.

## Known limitations
- No engineering agent execution loop.
- No model provider adapters or model router.
- No task scheduler or worker pool.
- No production trace collector, signal miner or replay engine.
- No capability generation or autonomous deployment.
- No browser, terminal or repository tool layer.

These are later milestones, not features to imply are implemented.
