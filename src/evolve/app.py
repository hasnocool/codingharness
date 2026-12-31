"""FastAPI application factory and health endpoints. Filename: app.py."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from evolve import __version__
from evolve.config import Settings, get_settings
from evolve.database import Database
from evolve.logging_config import configure_logging
from evolve.providers import PROVIDERS, build_router, catalog_for_provider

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
        # Zero-cost model router; with no provider keys it stays empty and
        # chat calls fail with a configuration error instead of spending.
        trace = None
        if active_settings.trace_directory:
            from evolve.tracing import TraceRecorder

            secrets = tuple(
                key.get_secret_value()
                for spec in PROVIDERS
                for key in active_settings.provider_api_keys(spec.provider_id)
            ) + (active_settings.database_url.get_secret_value(),)
            trace = TraceRecorder(
                Path(active_settings.trace_directory) / "app.trace.jsonl",
                run_id="app",
                secrets=secrets,
            )
        application.state.model_router = build_router(active_settings, trace=trace)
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
            router = getattr(application.state, "model_router", None)
            if router is not None:
                await router.aclose()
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

    @application.get("/api/v1/models", tags=["models"])
    async def list_models(request: Request) -> dict[str, Any]:
        """Report free-tier catalog, configured providers and cost policy.

        Reports key *presence* only; key values are never exposed. Makes no
        provider calls, so it cannot incur cost or rate-limit consumption.
        """
        router: Any = getattr(request.app.state, "model_router", None)
        configured: tuple[str, ...] = router.configured_provider_ids if router else ()
        return {
            "policy": {
                "mode": "paid_override" if active_settings.model_allow_paid_models else "free_only",
                "allow_paid_models": active_settings.model_allow_paid_models,
                "allowed_providers": list(active_settings.model_allowed_providers),
            },
            "preferences": list(active_settings.model_preferences),
            "providers": [
                {
                    "id": spec.provider_id,
                    "name": spec.display_name,
                    "configured": spec.provider_id in configured,
                    "allowed": (
                        not active_settings.model_allowed_providers
                        or spec.provider_id in active_settings.model_allowed_providers
                    ),
                    "models": [
                        {
                            "ref": model.ref,
                            "model_id": model.model_id,
                            "free_tier": model.free_tier,
                            "context_window_tokens": model.context_window_tokens,
                            "pricing_zero_cost": (
                                model.pricing.is_zero_cost if model.pricing else None
                            ),
                        }
                        for model in catalog_for_provider(spec.provider_id)
                    ],
                }
                for spec in PROVIDERS
            ],
        }

    return application


app = create_app()
