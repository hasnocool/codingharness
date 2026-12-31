# Project Evolve

**A Python-first, trace-driven self-improving software engineering harness.**

Project Evolve is an autonomous engineering platform designed to plan and execute software work, capture complete execution traces, learn from recurring failures and successful workflows, and improve its own capabilities through reproducible evaluation.

Its defining feedback loop is:

1. Execute engineering work.
2. Capture correlated messages, model calls, tool invocations, process output, artifacts and verification results.
3. Detect recurring signals and diagnose likely root causes.
4. Generate versioned candidate skills, tools, workflows, evaluators or runtime changes.
5. Replay historical tasks and run regression, security and performance evaluations.
6. Promote proven candidates through isolated canaries, retaining an immediate rollback path.

## Current status

The repository is being bootstrapped. The first milestone (M0) establishes the executable Python foundation, configuration, application lifecycle, persistence boundary, health endpoints, tests, CI and project operating standards. The full engineering runtime and evolution engine are subsequent milestones.

See:
- [Architecture](docs/ARCHITECTURE.md)
- [Technical specification](docs/TECHNICAL_SPECIFICATION.md)
- [Roadmap](docs/ROADMAP.md)
- [Next task](NEXT_TASK.md)
- [Agent operating standards](AGENTS.md)

## Design principles

- Python 3.12+ baseline; dependency and runtime compatibility are tested in CI.
- Async-first I/O, bounded concurrency, cancellation and explicit timeouts.
- Provider-independent model and tool interfaces.
- Durable task state and append-only trace evidence.
- Raw evidence is distinct from model-generated interpretations.
- Candidate improvements are isolated from production.
- Autonomous promotion is permitted only after policy-enforced evaluation gates.
- Security boundaries, credentials and destructive permissions cannot be expanded by the learning engine.
- No task is complete without verifiable acceptance evidence.

## Quick start

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), and Docker Compose (for PostgreSQL).

```bash
uv sync --extra dev
cp .env.example .env
docker compose up -d postgres
uv run alembic upgrade head
uv run evolve serve
```

The API is available at `http://127.0.0.1:8000`.

```bash
curl http://127.0.0.1:8000/health/live
curl http://127.0.0.1:8000/health/ready
```

For a local test database, set `DATABASE_URL=sqlite+aiosqlite:///./.evolve/evolve.db`. PostgreSQL is the intended shared/production database. Schema creation in application startup is disabled by default; use Alembic migrations.

## Development

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

See [Operations](docs/OPERATIONS.md) for configuration and local development details.
