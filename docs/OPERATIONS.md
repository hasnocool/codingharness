# Operations

## Prerequisites
Python 3.12+, uv, Docker Compose for PostgreSQL and Git.

## Local setup
1. Run uv sync --extra dev.
2. Copy .env.example to .env and review local settings.
3. Start PostgreSQL with docker compose up -d postgres.
4. Apply migrations with uv run alembic upgrade head.
5. Start the API with uv run evolve serve.

The API binds to 127.0.0.1:8000 by default. Do not expose the development server publicly.

## Environment variables
| Variable | Default | Meaning |
|---|---|---|
| EVOLVE_ENVIRONMENT | development | Runtime environment |
| EVOLVE_LOG_LEVEL | INFO | Structured log level |
| EVOLVE_HOST | 127.0.0.1 | API bind host |
| EVOLVE_PORT | 8000 | API bind port |
| EVOLVE_DATABASE_URL | local PostgreSQL URL | SQLAlchemy async URL |
| EVOLVE_DATABASE_ECHO | false | SQL statement logging |
| EVOLVE_DATABASE_CONNECT_TIMEOUT_SECONDS | 5 | Connection timeout |

Local Compose credentials are development-only. Replace them and use a secret manager before deployment.

## Database lifecycle
Run migrations explicitly: uv run alembic upgrade head; inspect with uv run alembic current. Never rely on application startup to create or mutate production schema.

For disposable local SQLite, set EVOLVE_DATABASE_URL to sqlite+aiosqlite:///./.evolve/evolve.db and create the parent directory before starting.

## Run and inspect
Run uv run evolve serve. Probe GET /health/live and GET /health/ready. Liveness reports process state; readiness verifies database connectivity. Readiness does not yet assert future domain subsystems are operational.

## Quality checks
Run uv run ruff check ., uv run ruff format --check ., uv run mypy src and uv run pytest.

## Logging and shutdown
Logs are structured and must not contain secrets. Trace payloads require retention/access policies before production use. The API lifespan disposes its async database engine on shutdown. Future worker roles must stop accepting work, checkpoint/cancel/drain within a grace period, release leases and close clients.
