"""Async SQLAlchemy database lifecycle. Filename: database.py."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


class Database:
    """Owns an async SQLAlchemy engine and its lifecycle."""

    def __init__(
        self,
        url: str,
        *,
        echo: bool = False,
        connect_timeout_seconds: float = 5.0,
    ) -> None:
        connect_args: dict[str, Any] = {}
        if url.startswith("postgresql+asyncpg://"):
            connect_args["timeout"] = connect_timeout_seconds
        self.engine: AsyncEngine = create_async_engine(
            url,
            echo=echo,
            pool_pre_ping=True,
            connect_args=connect_args,
        )

    async def ping(self) -> None:
        """Execute a database connectivity probe."""
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def dispose(self) -> None:
        """Close pooled connections."""
        await self.engine.dispose()
