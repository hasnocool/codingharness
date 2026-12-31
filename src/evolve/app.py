"""FastAPI application factory and health endpoints. Filename: app.py."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from evolve import __version__
from evolve.config import Settings, get_settings
from evolve.database import Database
from evolve.logging_config import configure_logging

logger = structlog.get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create an application instance with an isolated settings snapshot."""
    active_settings = settings or get_settings()
    configure_logging(active_settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        database = Database(
            active_settings.database_url.get_secret_value(),
            echo=active_settings.database_echo,
            connect_timeout_seconds=active_settings.database_connect_timeout_seconds,
        )
        application.state.database = database
        logger.info(
            "application_starting",
            environment=active_settings.environment,
            version=__version__,
        )
        try:
            await database.ping()
            logger.info("database_connected")
            yield
        finally:
            await database.dispose()
            logger.info("application_stopped")

    application = FastAPI(
        title=active_settings.app_name,
        version=__version__,
        lifespan=lifespan,
    )

    @application.get("/health/live", tags=["health"])
    async def live() -> dict[str, str]:
        """Report process liveness without downstream checks."""
        return {"status": "ok", "service": active_settings.app_name}

    @application.get("/health/ready", tags=["health"], response_model=None)
    async def ready(request: Request) -> Any:
        """Report readiness after checking the configured database."""
        database: Any = getattr(request.app.state, "database", None)
        if database is None:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "reason": "database_not_initialized"},
            )
        try:
            await database.ping()
        except Exception:
            logger.exception("readiness_check_failed")
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "reason": "database_unavailable"},
            )
        return {"status": "ready"}

    return application


app = create_app()
