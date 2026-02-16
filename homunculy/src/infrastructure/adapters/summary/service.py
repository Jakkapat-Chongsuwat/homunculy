"""Asynchronous conversation summarization service."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

from common.logger import get_logger
from domain.interfaces import (
    CONTEXT_CHANNEL,
    CONTEXT_TENANT_ID,
    CONTEXT_USER_ID,
    DEFAULT_CHANNEL,
    DEFAULT_TENANT_ID,
    ContextView,
    JsonValue,
    SummarizeFn,
    SummaryPort,
    context_text,
)
from domain.interfaces.store import StorePort

logger = get_logger(__name__)

ROLE_TOOL = "tool"
ROLE_FUNCTION = "function"
ROLE_ASSISTANT = "assistant"
SUMMARY_NAMESPACE = "conversation_summary"
SUMMARY_KEY_PREFIX = "session"
SUMMARY_FIELD_CONTENT = "content"
SUMMARY_FIELD_DIGEST = "digest"
SUMMARY_FIELD_UPDATED_AT = "updated_at"


class ConversationSummaryService(SummaryPort):
    """Manage rolling summaries without blocking request flow."""

    def __init__(
        self,
        store: StorePort | None,
        trigger_tokens: int,
        summary_tokens: int,
        enabled: bool = True,
    ) -> None:
        self._store = store
        self._trigger_tokens = trigger_tokens
        self._summary_tokens = summary_tokens
        self._enabled = enabled and store is not None
        self._tasks: set[asyncio.Task[None]] = set()

    def get_summary(self, session_id: str, context: ContextView | None) -> str | None:
        """Read cached summary for a session."""
        store = self._store
        if not self._enabled or store is None:
            return None
        item = store.get(_namespace(session_id, context), _summary_key(session_id))
        if not item:
            return None
        value = item.value.get(SUMMARY_FIELD_CONTENT)
        return value if isinstance(value, str) and value else None

    def maybe_schedule(
        self,
        session_id: str,
        context: ContextView | None,
        messages: Sequence[object],
        summarize_fn: SummarizeFn,
    ) -> None:
        """Schedule a background summary job if threshold is reached."""
        store = self._store
        if not self._enabled or store is None:
            return
        transcript = _transcript(messages)
        if _token_estimate(transcript) < self._trigger_tokens:
            return
        digest = _digest(transcript)
        ns = _namespace(session_id, context)
        key = _summary_key(session_id)
        existing = store.get(ns, key)
        if existing and existing.value.get(SUMMARY_FIELD_DIGEST) == digest:
            return
        task = asyncio.create_task(
            self._run_summary(ns, key, transcript, digest, summarize_fn),
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        """Wait for all currently scheduled jobs (used in tests/shutdown)."""
        if not self._tasks:
            return
        await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def _run_summary(
        self,
        namespace: tuple[str, ...],
        key: str,
        transcript: str,
        digest: str,
        summarize_fn: SummarizeFn,
    ) -> None:
        """Compute and persist summary in background."""
        store = self._store
        if store is None:
            return
        try:
            content = (await summarize_fn(transcript, self._summary_tokens)).strip()
            if not content:
                return
            store.put(
                namespace,
                key,
                {
                    SUMMARY_FIELD_CONTENT: content,
                    SUMMARY_FIELD_DIGEST: digest,
                    SUMMARY_FIELD_UPDATED_AT: datetime.now(UTC).isoformat(),
                },
            )
            logger.debug("Conversation summary updated", namespace=namespace)
        except Exception:
            logger.warning("Background summarization failed", exc_info=True)


def _namespace(session_id: str, context: ContextView | None) -> tuple[str, str, str, str]:
    tenant = context_text(context, CONTEXT_TENANT_ID, DEFAULT_TENANT_ID)
    channel = context_text(context, CONTEXT_CHANNEL, DEFAULT_CHANNEL)
    user = context_text(context, CONTEXT_USER_ID, session_id)
    return (SUMMARY_NAMESPACE, tenant, channel, user)


def _summary_key(session_id: str) -> str:
    return f"{SUMMARY_KEY_PREFIX}:{session_id}"


def _transcript(messages: Sequence[object]) -> str:
    lines: list[str] = []
    for msg in messages:
        role = _role(msg)
        if role in {ROLE_TOOL, ROLE_FUNCTION}:
            continue
        content = _content(msg).strip()
        if not content:
            continue
        lines.append(f"{role}: {content}")
    return "\n".join(lines)


def _role(msg: object) -> str:
    if hasattr(msg, "type"):
        return str(getattr(msg, "type") or ROLE_ASSISTANT)
    if isinstance(msg, Mapping):
        role = msg.get("role")
        return role if isinstance(role, str) and role else ROLE_ASSISTANT
    return ROLE_ASSISTANT


def _content(msg: object) -> str:
    if hasattr(msg, "content"):
        return str(getattr(msg, "content") or "")
    if isinstance(msg, Mapping):
        content: JsonValue | None = msg.get("content")
        return str(content or "")
    return str(msg)


def _token_estimate(text: str) -> int:
    return max(1, len(text) // 4)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
