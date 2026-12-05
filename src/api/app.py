"""FastAPI application factory, health probes, and optional MCP HTTP mount."""

from __future__ import annotations

import importlib
import inspect
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.routes import api_router
from src.config import get_settings
from src.constants import DATA_DIR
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

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    fastapi_app.include_router(api_router)

    if mcp_subapp is not None:
        fastapi_app.mount("/mcp", mcp_subapp)
        fastapi_app.state.mcp_mounted = True
    else:
        fastapi_app.state.mcp_mounted = False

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
