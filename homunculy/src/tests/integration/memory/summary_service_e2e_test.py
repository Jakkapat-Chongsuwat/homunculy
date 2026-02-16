"""E2E tests for conversation summarization across store implementations."""

from __future__ import annotations

import asyncio

import pytest

from infrastructure.adapters.store import InMemoryStoreAdapter, SQLiteStoreAdapter
from infrastructure.adapters.summary import ConversationSummaryService


@pytest.fixture(params=["inmemory", "sqlite"])
def summary_service(request, tmp_path):
    """Create summary service with either in-memory or sqlite store."""
    if request.param == "inmemory":
        store = InMemoryStoreAdapter()
    else:
        db_file = tmp_path / "summary_e2e.db"
        store = SQLiteStoreAdapter(str(db_file))
    return ConversationSummaryService(
        store=store,
        trigger_tokens=1,
        summary_tokens=80,
        enabled=True,
    )


@pytest.mark.asyncio
async def test_summary_persists_and_updates_with_new_transcript(summary_service) -> None:
    """E2E: summary persists and updates when transcript changes."""

    async def summarize(transcript: str, _: int) -> str:
        return f"SUM:{transcript}"

    ctx = {"tenant_id": "t1", "channel": "line", "user_id": "u1"}
    m1 = [{"role": "user", "content": "hello first message"}]
    m2 = [{"role": "user", "content": "hello second message"}]

    summary_service.maybe_schedule("s1", ctx, m1, summarize)
    await summary_service.drain()
    first = summary_service.get_summary("s1", ctx)

    summary_service.maybe_schedule("s1", ctx, m2, summarize)
    await summary_service.drain()
    second = summary_service.get_summary("s1", ctx)

    assert first is not None
    assert second is not None
    assert first != second


@pytest.mark.asyncio
async def test_summary_dedupes_same_transcript(summary_service) -> None:
    """E2E: same transcript is summarized once (dedupe by digest)."""
    calls = 0

    async def summarize(_: str, __: int) -> str:
        nonlocal calls
        calls += 1
        return "stable summary"

    ctx = {"tenant_id": "t1", "channel": "line", "user_id": "u1"}
    messages = [{"role": "user", "content": "same transcript payload"}]

    summary_service.maybe_schedule("s1", ctx, messages, summarize)
    await summary_service.drain()
    summary_service.maybe_schedule("s1", ctx, messages, summarize)
    await summary_service.drain()

    assert calls == 1
    assert summary_service.get_summary("s1", ctx) == "stable summary"


@pytest.mark.asyncio
async def test_summary_ignores_tool_and_function_messages(summary_service) -> None:
    """E2E: tool/function messages do not pollute transcript summary."""

    async def summarize(transcript: str, _: int) -> str:
        return transcript

    ctx = {"tenant_id": "t1", "channel": "line", "user_id": "u1"}
    messages = [
        {"role": "tool", "content": "internal tool output"},
        {"role": "function", "content": "function call metadata"},
        {"role": "user", "content": "real user message"},
    ]

    summary_service.maybe_schedule("s1", ctx, messages, summarize)
    await summary_service.drain()

    result = summary_service.get_summary("s1", ctx)
    assert result is not None
    assert "tool" not in result
    assert "function" not in result
    assert "user: real user message" in result


@pytest.mark.asyncio
async def test_summary_isolated_by_tenant_context(summary_service) -> None:
    """E2E: summaries are isolated per tenant/channel/user namespace."""

    async def summarize(transcript: str, _: int) -> str:
        return f"SUM:{transcript}"

    ctx_a = {"tenant_id": "tenant_a", "channel": "line", "user_id": "u1"}
    ctx_b = {"tenant_id": "tenant_b", "channel": "line", "user_id": "u1"}

    summary_service.maybe_schedule(
        "session_shared",
        ctx_a,
        [{"role": "user", "content": "tenant A fact"}],
        summarize,
    )
    summary_service.maybe_schedule(
        "session_shared",
        ctx_b,
        [{"role": "user", "content": "tenant B fact"}],
        summarize,
    )
    await summary_service.drain()

    a_summary = summary_service.get_summary("session_shared", ctx_a)
    b_summary = summary_service.get_summary("session_shared", ctx_b)

    assert a_summary is not None
    assert b_summary is not None
    assert a_summary != b_summary


@pytest.mark.asyncio
async def test_summary_schedule_is_non_blocking(summary_service) -> None:
    """E2E: scheduling returns immediately while summary runs in background."""
    started = asyncio.Event()
    allow_finish = asyncio.Event()

    async def summarize(_: str, __: int) -> str:
        started.set()
        await allow_finish.wait()
        return "done"

    ctx = {"tenant_id": "t1", "channel": "line", "user_id": "u1"}

    summary_service.maybe_schedule(
        "s1",
        ctx,
        [{"role": "user", "content": "trigger summary background"}],
        summarize,
    )

    await started.wait()
    allow_finish.set()
    await summary_service.drain()

    assert summary_service.get_summary("s1", ctx) == "done"
