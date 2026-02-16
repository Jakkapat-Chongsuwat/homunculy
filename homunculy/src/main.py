"""
Homunculy - 2026 Hybrid Dual-System AI Agent.

Clean Architecture entrypoint - ALL dependency wiring happens here.

Architecture:
- ReflexLayer: Fast responses (<300ms) - greetings, acknowledgments
- CognitionLayer: Deep reasoning - LangGraph with tools
- DualSystemOrchestrator: Coordinates both in parallel

Usage:
    python -m main              # API mode (FastAPI server)
    python -m main --api        # API mode (FastAPI server)
"""

from __future__ import annotations

from common.logger import configure_logging, get_logger
from infrastructure.dependency_injection import RuntimeWiringState

configure_logging()
logger = get_logger(__name__)

try:
    from common.telemetry import configure_opentelemetry

    configure_opentelemetry()
except Exception as e:
    logger.debug("OpenTelemetry not configured", error=str(e))


# =============================================================================
# API Mode (FastAPI) - Wires all dependencies
# =============================================================================


def create_api():
    """Create FastAPI app with dependency wiring."""
    from presentation.http import create_app
    from settings import APP_NAME, APP_VERSION

    return create_app(
        name=APP_NAME,
        version=APP_VERSION,
        on_startup=_wire_dependencies,
        on_shutdown=_cleanup_dependencies,
    )


# Global state for cleanup
_state = RuntimeWiringState()


async def _wire_dependencies() -> None:
    """Wire dependencies at startup using centralized composition root."""
    from infrastructure.container import container
    from infrastructure.dependency_injection import wire_runtime_dependencies

    await wire_runtime_dependencies(container, _state)


async def _cleanup_dependencies() -> None:
    """Cleanup dependencies at shutdown using centralized composition root."""
    from infrastructure.container import container
    from infrastructure.dependency_injection import cleanup_runtime_dependencies

    await cleanup_runtime_dependencies(container, _state)


# FastAPI app instance (for uvicorn)
app = create_api()


# =============================================================================
# CLI Entrypoint
# =============================================================================


def main() -> None:
    """CLI entrypoint."""
    _run_api_server()


def _run_api_server() -> None:
    """Run FastAPI server."""
    import uvicorn

    from settings import settings

    uvicorn.run(
        "main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=settings.app.debug,
    )


if __name__ == "__main__":
    main()
