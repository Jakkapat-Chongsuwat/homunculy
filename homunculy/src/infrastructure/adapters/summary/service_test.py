"""Tests for ConversationSummaryService."""

from __future__ import annotations

import asyncio

import pytest

from infrastructure.adapters.store import InMemoryStoreAdapter
from infrastructure.adapters.summary import ConversationSummaryService


@pytest.mark.asyncio
async def test_schedules_and_persists_summary() -> None:
    """Background summarization persists summary for tenant-scoped namespace."""
    store = InMemoryStoreAdapter()
    service = ConversationSummaryService(
        store=store,
        trigger_tokens=5,
        summary_tokens=64,
        enabled=True,
    )

    async def summarize(_: str, __: int) -> str:
        await asyncio.sleep(0)
        return "short summary"

    messages = [
        {"role": "user", "content": "hello there this should trigger summary"},
        {"role": "assistant", "content": "got it"},
    ]
    ctx = {"tenant_id": "t1", "channel": "line", "user_id": "u1"}

    service.maybe_schedule("s1", ctx, messages, summarize)
    await service.drain()

    result = service.get_summary("s1", ctx)
    assert result == "short summary"


@pytest.mark.asyncio
async def test_dedupes_same_transcript() -> None:
    """Same transcript hash should not schedule duplicate work."""
    store = InMemoryStoreAdapter()
    service = ConversationSummaryService(
        store=store,
        trigger_tokens=1,
        summary_tokens=64,
        enabled=True,
    )
    calls = 0

    async def summarize(_: str, __: int) -> str:
        nonlocal calls
        calls += 1
        return "summary"

    messages = [{"role": "user", "content": "same transcript"}]
    ctx = {"tenant_id": "t1", "channel": "line", "user_id": "u1"}

    service.maybe_schedule("s1", ctx, messages, summarize)
    await service.drain()
    service.maybe_schedule("s1", ctx, messages, summarize)
    await service.drain()

    assert calls == 1


@pytest.mark.asyncio
async def test_namespace_isolation_across_tenants() -> None:
    """Summaries are isolated by tenant/channel/user/session."""
    store = InMemoryStoreAdapter()
    service = ConversationSummaryService(
        store=store,
        trigger_tokens=1,
        summary_tokens=64,
        enabled=True,
    )

    async def summarize(transcript: str, _: int) -> str:
        return f"SUM:{transcript}"

    ctx1 = {"tenant_id": "t1", "channel": "line", "user_id": "u1"}
    ctx2 = {"tenant_id": "t2", "channel": "line", "user_id": "u1"}

    service.maybe_schedule(
        "s1",
        ctx1,
        [{"role": "user", "content": "tenant one message"}],
        summarize,
    )
    service.maybe_schedule(
        "s1",
        ctx2,
        [{"role": "user", "content": "tenant two message"}],
        summarize,
    )
    await service.drain()

    assert service.get_summary("s1", ctx1) is not None
    assert service.get_summary("s1", ctx2) is not None
    assert service.get_summary("s1", ctx1) != service.get_summary("s1", ctx2)


@pytest.mark.asyncio
async def test_non_blocking_schedule_returns_immediately() -> None:
    """Scheduling should not await summary completion."""
    store = InMemoryStoreAdapter()
    service = ConversationSummaryService(
        store=store,
        trigger_tokens=1,
        summary_tokens=64,
        enabled=True,
    )

    started = asyncio.Event()
    allow_finish = asyncio.Event()

    async def summarize(_: str, __: int) -> str:
        started.set()
        await allow_finish.wait()
        return "done"

    messages = [{"role": "user", "content": "trigger"}]
    ctx = {"tenant_id": "t1", "channel": "line", "user_id": "u1"}

    service.maybe_schedule("s1", ctx, messages, summarize)
    await started.wait()
    allow_finish.set()
    await service.drain()

    assert service.get_summary("s1", ctx) == "done"
