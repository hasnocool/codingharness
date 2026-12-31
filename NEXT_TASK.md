# Project Evolve — Next Task

## Current milestone
M0 — Executable foundation

## Bootstrap status
The repository has been initialized with the Python package, configuration, FastAPI lifecycle, asynchronous database connectivity, Alembic migration, health endpoints, tests, CI and architecture/operating documents.

## Completed
- [x] Initialize repository and product mission.
- [x] Define Python 3.12+ baseline and async-first standards.
- [x] Define modular architecture and domain boundaries.
- [x] Add configuration, logging, database and application lifecycle foundation.
- [x] Add initial database migration.
- [x] Add liveness/readiness endpoints.
- [x] Add tests and CI workflow.
- [x] Document architecture, data, trace, security, testing and operations.
- [ ] Execute CI on GitHub and resolve environment-specific failures.
- [ ] Verify clean installation and PostgreSQL migration/startup.
- [ ] Complete independent M0 review.

## Next actionable task: M0 verification and hardening
1. Clone the repository into a clean Python 3.12+ environment.
2. Run uv sync --extra dev.
3. Start PostgreSQL with docker compose up -d postgres.
4. Run uv run alembic upgrade head.
5. Run lint, formatting, type checks and tests.
6. Start the API and verify /health/live and /health/ready.
7. Review migration behavior, readiness, shutdown and error handling.
8. Fix verified failures and record exact evidence here.

## M0 exit criteria
- Clean installation succeeds on the supported baseline.
- Database migration succeeds against PostgreSQL.
- Application starts and shuts down cleanly.
- Health endpoints return correct status.
- Test, lint, format and type checks pass.
- CI executes the required checks.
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
