"""Shared asynchronous API test fixtures."""

from collections.abc import AsyncIterator

import pytest_asyncio
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from evolve.app import create_app
from evolve.config import Settings


@pytest_asyncio.fixture
async def client(tmp_path) -> AsyncIterator[AsyncClient]:
    """Run the app lifespan with an isolated SQLite database."""
    database_path = tmp_path / "evolve-test.db"
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite+aiosqlite:///{database_path}",
        environment="test",
        log_level="WARNING",
    )
    application = create_app(settings)

    async with LifespanManager(application) as manager:
        async with AsyncClient(
            transport=ASGITransport(app=manager.app),
            base_url="http://test",
        ) as test_client:
            yield test_client
