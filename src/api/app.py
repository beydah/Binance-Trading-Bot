"""FastAPI application factory, health probes, and optional MCP HTTP mount."""

from __future__ import annotations

import importlib
import inspect
import secrets
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.routes import api_router, verify_api_key
from src.config import get_settings
from src.constants import DATA_DIR
from src.services.telemetry import (
    get_telemetry_snapshot,
    record_http_request,
    render_prometheus_metrics,
)
from src.utils.logger import LOGGER


def _build_mcp_subapp() -> tuple[Any | None, Any | None]:
    """Import `src.mcp.server` if present and construct its HTTP ASGI sub-application."""
    try:
        mcp_module = importlib.import_module("src.mcp.server")
    except ImportError:
        return None, None
    except Exception as exc:
        LOGGER.warning(f"Unable to import src.mcp.server: {exc}")
        return None, None

    mcp_instance = getattr(mcp_module, "mcp", None)
    if mcp_instance is None:
        return None, None

    factory = None
    if hasattr(mcp_instance, "streamable_http_app"):
        factory = mcp_instance.streamable_http_app
    elif hasattr(mcp_instance, "http_app"):
        factory = mcp_instance.http_app

    if not callable(factory):
        return None, None

    try:
        sig = inspect.signature(factory)
        if "streamable_http_path" in sig.parameters:
            subapp = factory(streamable_http_path="/")
        else:
            subapp = factory()
        return mcp_instance, subapp
    except Exception as exc:
        LOGGER.warning(f"Failed building MCP Streamable HTTP sub-application: {exc}")
        return None, None


def create_app() -> FastAPI:
    """Create and configure the FastAPI control plane application."""
    mcp_instance, mcp_subapp = _build_mcp_subapp()

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        if mcp_subapp is not None:
            lifespan_ctx = getattr(getattr(mcp_subapp, "router", None), "lifespan_context", None)
            if callable(lifespan_ctx):
                async with lifespan_ctx(mcp_subapp):
                    yield
                return
            session_manager = getattr(mcp_instance, "session_manager", None)
            if session_manager is not None and hasattr(session_manager, "run"):
                async with session_manager.run():
                    yield
                return
        yield

    fastapi_app = FastAPI(
        title="Binance Trading Bot Control Plane",
        version="0.2.0",
        description="REST control plane, health probes, Gemini AI signal analysis, and MCP transport.",
        lifespan=lifespan,
    )

    active_settings = get_settings()
    cors_origins = list(
        getattr(
            active_settings,
            "cors_origins_list",
            ["http://localhost:3000", "http://127.0.0.1:3000"],
        )
    )
    allow_credentials = "*" not in cors_origins

    @fastapi_app.middleware("http")
    async def enforce_mcp_auth(request: Request, call_next: Any) -> Response:
        """Enforce `API_SECRET_KEY` on `/mcp` endpoints when configured."""
        path = request.url.path
        if path == "/mcp" or path.startswith("/mcp/"):
            expected_key = get_settings().api_secret_key
            if expected_key:
                provided = request.headers.get("x-api-key")
                if provided is None:
                    auth_header = request.headers.get("authorization", "")
                    if auth_header.lower().startswith("bearer "):
                        provided = auth_header[7:].strip()
                if not provided or not secrets.compare_digest(
                    provided.encode("utf-8"), expected_key.encode("utf-8")
                ):
                    return JSONResponse(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        content={"detail": "Invalid or missing API key."},
                    )
        return await call_next(request)

    @fastapi_app.middleware("http")
    async def record_http_telemetry(request: Request, call_next: Any) -> Response:
        """Record low-cardinality HTTP request count and duration metrics."""
        start_time = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - start_time
            route_obj = request.scope.get("route")
            route_label = getattr(route_obj, "path", None) or "unmatched"
            record_http_request(request.method, route_label, status_code, elapsed)

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=allow_credentials,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-API-Key", "Authorization"],
    )

    fastapi_app.include_router(api_router)

    if mcp_subapp is not None:
        fastapi_app.mount("/mcp", mcp_subapp)
        fastapi_app.state.mcp_mounted = True
    else:
        fastapi_app.state.mcp_mounted = False

    @fastapi_app.get(
        "/metrics",
        tags=["observability"],
        dependencies=[Depends(verify_api_key)],
    )
    def prometheus_metrics() -> Response:
        """Expose Prometheus metrics when `METRICS_ENABLED` is true."""
        current_settings = get_settings()
        if not getattr(current_settings, "metrics_enabled", True):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Prometheus metrics are disabled.",
            )
        payload, content_type = render_prometheus_metrics()
        return Response(content=payload, media_type=content_type)

    @fastapi_app.get(
        "/api/v1/telemetry",
        tags=["observability"],
        dependencies=[Depends(verify_api_key)],
    )
    def telemetry_snapshot() -> dict[str, Any]:
        """Return a JSON snapshot of collected Prometheus metrics and recent OTel spans."""
        return get_telemetry_snapshot()

    @fastapi_app.get("/health/live", tags=["health"])
    def health_live() -> dict[str, str]:
        """Liveness probe confirming the ASGI event loop is responsive."""
        return {"status": "alive"}

    @fastapi_app.get("/health/ready", tags=["health"])
    def health_ready() -> JSONResponse:
        """Readiness probe verifying configuration and writable `DATA_DIR` storage."""
        try:
            active_settings = get_settings()
            target_dir = Path(active_settings.data_dir or DATA_DIR)
            target_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=target_dir):
                pass
        except Exception as exc:
            LOGGER.error(f"Readiness check failed: {exc}")
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "not_ready", "detail": str(exc)},
            )

        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "ready",
                "data_dir": str(target_dir),
                "mcp_mounted": bool(fastapi_app.state.mcp_mounted),
            },
        )

    return fastapi_app


app = create_app()
