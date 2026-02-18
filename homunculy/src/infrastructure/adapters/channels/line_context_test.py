"""Unit tests for LINE channel context enrichment."""

from __future__ import annotations

import pytest

from domain.interfaces import ChannelTokenProviderPort
from infrastructure.adapters.channels.line_context import LineChannelContextAdapter


class _StubTokens(ChannelTokenProviderPort):
    def get_token(self, tenant_id: str, channel: str, target_id: str) -> str | None:
        return "token-123"

    def get_secret(self, tenant_id: str, channel: str, target_id: str) -> str | None:
        return None


@pytest.mark.asyncio
async def test_enriches_group_sender_and_members(monkeypatch) -> None:
    adapter = LineChannelContextAdapter(_StubTokens())

    async def fake_get_json(url: str, token: str) -> dict:
        if "/members/ids" in url:
            return {"memberIds": ["u1", "u2", "u3"]}
        return {"displayName": "Alice"}

    monkeypatch.setattr("infrastructure.adapters.channels.line_context._get_json", fake_get_json)

    ctx = await adapter.enrich_inbound(
        tenant_id="t1",
        channel="line",
        source_type="group",
        target_id="g1",
        sender_id="u1",
    )

    assert ctx["sender_id"] == "u1"
    assert ctx["sender_name"] == "Alice"
    assert ctx["line_source_type"] == "group"
    assert ctx["line_conversation_id"] == "g1"
    assert ctx["line_conversation_member_ids"] == ["u1", "u2", "u3"]
    assert ctx["line_conversation_member_count"] == 3


@pytest.mark.asyncio
async def test_returns_empty_for_non_line_channel() -> None:
    adapter = LineChannelContextAdapter(_StubTokens())

    ctx = await adapter.enrich_inbound(
        tenant_id="t1",
        channel="discord",
        source_type="group",
        target_id="g1",
        sender_id="u1",
    )

    assert ctx == {}


@pytest.mark.asyncio
async def test_degrades_gracefully_on_api_failure(monkeypatch) -> None:
    adapter = LineChannelContextAdapter(_StubTokens())

    async def boom(url: str, token: str) -> dict:
        raise RuntimeError("down")

    monkeypatch.setattr("infrastructure.adapters.channels.line_context._get_json", boom)

    ctx = await adapter.enrich_inbound(
        tenant_id="t1",
        channel="line",
        source_type="group",
        target_id="g1",
        sender_id="u9",
    )

    assert ctx["sender_id"] == "u9"
    assert ctx["line_source_type"] == "group"
    assert ctx["line_conversation_id"] == "g1"
