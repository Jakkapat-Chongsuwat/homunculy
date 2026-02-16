"""Application composition root helpers.

This module is the Python equivalent of a centralized dependency-registration
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from dependency_injector import providers

from common.logger import get_logger
from infrastructure.adapters.factory import (
    create_cognition,
    create_dual_system,
    create_emotion_detector,
    create_orchestrator,
    create_reflex,
)
from infrastructure.adapters.store import SQLiteStoreAdapter
from settings.gateway import gateway_settings

logger = get_logger(__name__)


@dataclass(slots=True)
class RuntimeWiringState:
    """Runtime-scoped resources created during app startup."""

    checkpointer: Any | None = None
    store: SQLiteStoreAdapter | None = None


def _store_adapter() -> SQLiteStoreAdapter:
    return SQLiteStoreAdapter("data/memory.db")


async def wire_runtime_dependencies(container, state: RuntimeWiringState) -> None:
    """Wire runtime dependencies into the DI container."""
    state.checkpointer = await _create_checkpointer()
    state.store = _store_adapter()
    container.checkpointer.override(state.checkpointer.checkpointer)
    container.store.override(providers.Object(state.store))

    orchestrator = _orchestrator(state)
    _wire_dual_system_if_enabled(container, orchestrator)
    _wire_orchestrator(container, orchestrator)

    logger.info(
        "Dependencies wired",
        mode="api",
        dual_system=gateway_settings.use_dual_system,
        reflex=gateway_settings.enable_reflex and gateway_settings.use_dual_system,
    )


def _orchestrator(state: RuntimeWiringState):
    if state.checkpointer is None or state.store is None:
        raise RuntimeError("Runtime dependencies not initialized")
    return create_orchestrator(
        checkpointer=state.checkpointer.checkpointer,
        store=state.store,
    )


def _wire_dual_system_if_enabled(container, orchestrator) -> None:
    if not gateway_settings.use_dual_system:
        return
    reflex = create_reflex(enabled=gateway_settings.enable_reflex)
    cognition = create_cognition(orchestrator=orchestrator)
    emotion = create_emotion_detector()
    dual_system = create_dual_system(reflex, cognition, emotion)
    container.dual_system.override(providers.Object(dual_system))


def _wire_orchestrator(container, orchestrator) -> None:
    container.orchestrator.override(providers.Object(orchestrator))
    if not gateway_settings.use_dual_system:
        container.gateway_orchestrator.override(providers.Object(orchestrator))


async def cleanup_runtime_dependencies(container, state: RuntimeWiringState) -> None:
    """Cleanup runtime-scoped dependencies."""
    if state.store and hasattr(state.store, "close"):
        state.store.close()
    if state.checkpointer:
        await state.checkpointer.cleanup()

    _reset_runtime_overrides(container)
    state.store = None
    state.checkpointer = None
    logger.info("Dependencies cleaned up")


def _reset_runtime_overrides(container) -> None:
    if container.orchestrator.overridden:
        container.orchestrator.reset_override()
    if container.gateway_orchestrator.overridden:
        container.gateway_orchestrator.reset_override()
    if container.dual_system.overridden:
        container.dual_system.reset_override()
    if container.checkpointer.overridden:
        container.checkpointer.reset_override()
    if container.store.overridden:
        container.store.reset_override()


async def _create_checkpointer():
    from infrastructure.persistence import CheckpointerFactory
    from settings.checkpointer import checkpointer_settings

    if checkpointer_settings.type == "sqlite":
        return await CheckpointerFactory.create_sqlite(checkpointer_settings.sqlite_path)
    if checkpointer_settings.type == "postgres":
        return await CheckpointerFactory.create_postgres(_build_db_url())
    return CheckpointerFactory.create_memory()


def _build_db_url() -> str:
    import os

    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5432")
    name = os.getenv("DB_NAME", "homunculy")
    user = os.getenv("DB_USER", "postgres")
    password = os.getenv("DB_PASSWORD", "")
    return f"postgresql://{user}:{password}@{host}:{port}/{name}"
