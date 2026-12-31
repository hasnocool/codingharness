.PHONY: install test lint format typecheck check serve db-up db-down migrate

install:
	uv sync --extra dev

test:
	uv run pytest

lint:
	uv run ruff check .

format:
	uv run ruff format .

typecheck:
	uv run mypy src

check: lint
	uv run ruff format --check .
	uv run mypy src
	uv run pytest

serve:
	uv run evolve serve

db-up:
	docker compose up -d postgres

db-down:
	docker compose down

migrate:
	uv run alembic upgrade head
