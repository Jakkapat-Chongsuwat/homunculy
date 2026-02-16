"""Shared strongly typed context and JSON-like payload contracts."""

from __future__ import annotations

from collections.abc import Mapping

type JsonPrimitive = str | int | float | bool | None
type JsonValue = JsonPrimitive | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]
type ObjectMap = dict[str, object]
type ContextMap = JsonObject
type ContextView = Mapping[str, JsonValue]

CONTEXT_TENANT_ID = "tenant_id"
CONTEXT_CHANNEL = "channel"
CONTEXT_USER_ID = "user_id"
CONTEXT_THREAD_ID = "thread_id"
CONTEXT_USER_NAME = "user_name"
CONTEXT_LANGUAGE = "language"
CONTEXT_PERSONA = "persona"
CONTEXT_MEMORIES = "memories"

DEFAULT_TENANT_ID = "default"
DEFAULT_CHANNEL = "unknown"
DEFAULT_THREAD_ID = "default"


def context_text(context: ContextView | None, key: str, fallback: str) -> str:
    """Safely read a string value from context."""
    if not context:
        return fallback
    value = context.get(key)
    return value if isinstance(value, str) and value else fallback


def context_with_thread_id(context: ContextView | None, thread_id: str) -> ContextMap:
    """Return context copy with a guaranteed thread ID."""
    output: ContextMap = dict(context or {})
    output[CONTEXT_THREAD_ID] = thread_id
    return output
