from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.core.logging import configure_logging
from app.core.observability import RequestObservabilityMiddleware
from app.services.live_sync import run_live_sync_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start/stop the in-process incremental data sync."""
    sync_task: asyncio.Task | None = None
    if settings.live_sync_enabled:
        sync_task = asyncio.create_task(run_live_sync_loop(), name="live-sync")
    try:
        yield
    finally:
        if sync_task is not None:
            sync_task.cancel()
            with suppress(asyncio.CancelledError):
                await sync_task


def create_app() -> FastAPI:
    configure_logging(settings.log_level, json_format=settings.log_json)
    docs_enabled = settings.enable_docs
    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-CSRF-Token"],
        expose_headers=["X-Total-Count"],
    )

    api_csp = (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
        "form-action 'none'"
    )
    docs_csp = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )

    @app.middleware("http")
    async def _security_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=()"
        )
        path = request.url.path
        is_docs = docs_enabled and (
            path == "/docs" or path.startswith("/docs/") or path == "/redoc"
        )
        response.headers["Content-Security-Policy"] = (
            docs_csp if is_docs else api_csp
        )
        return response

    # Added last so it wraps the security-header middleware and every
    # response (including 4xx/5xx from routes) gets a request ID and log line.
    app.add_middleware(RequestObservabilityMiddleware)

    app.include_router(api_router, prefix="/api")

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok", "app": settings.app_name, "version": settings.version}

    @app.get("/health/live", tags=["meta"])
    def health_live() -> dict:
        """Process liveness; no dependencies are touched."""
        return {"status": "ok"}

    @app.get("/health/ready", tags=["meta"])
    def health_ready(response: Response) -> dict:
        """Readiness: the API is only ready when the database answers."""
        from sqlalchemy import text

        from app.db.session import engine

        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception:
            response.status_code = 503
            return {"status": "unavailable", "database": "error"}
        return {
            "status": "ready",
            "database": "ok",
            "app": settings.app_name,
            "version": settings.version,
        }

    return app


app = create_app()
