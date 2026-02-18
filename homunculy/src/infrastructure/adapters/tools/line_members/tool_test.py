"""Tests for LINE member refresh tool."""

from __future__ import annotations

import pytest

from infrastructure.adapters.tools.line_members.tool import refresh_group_members_impl


class _StubContext:
    def __init__(self, payload: dict):
        self._payload = payload

    async def enrich_inbound(
        self,
        tenant_id: str,
        channel: str,
        source_type: str,
        target_id: str,
        sender_id: str,
    ) -> dict:
        return self._payload


class _StubSync:
    def __init__(self, member_ids: list[str]):
        self._member_ids = member_ids

    def active_member_ids(self, group_id: str) -> list[str]:
        return list(self._member_ids)


class _StubContainer:
    def __init__(self, context_payload: dict, cached_ids: list[str]):
        self._ctx = _StubContext(context_payload)
        self._sync = _StubSync(cached_ids)

    def channel_context(self):
        return self._ctx

    def participant_sync(self):
        return self._sync


@pytest.mark.asyncio
async def test_refresh_group_members_lists_named_members(monkeypatch) -> None:
    payload = {
        "line_conversation_member_ids": ["U1", "U2"],
        "line_conversation_members": [
            {"user_id": "U1", "display_name": "Alice"},
            {"user_id": "U2", "display_name": "Bob"},
        ],
    }
    monkeypatch.setattr(
        "infrastructure.adapters.tools.line_members.tool.container",
        _StubContainer(payload, []),
    )

    text = await refresh_group_members_impl(
        {
            "configurable": {
                "tenant_id": "default",
                "channel": "line",
                "source_type": "group",
                "target_id": "C1",
                "sender_id": "U1",
            }
        }
    )

    assert "Alice" in text
    assert "Bob" in text
    assert "Current members (2)" in text


@pytest.mark.asyncio
async def test_refresh_group_members_falls_back_to_cached_ids(monkeypatch) -> None:
    monkeypatch.setattr(
        "infrastructure.adapters.tools.line_members.tool.container",
        _StubContainer({}, ["U1", "U2", "U3"]),
    )

    text = await refresh_group_members_impl(
        {
            "configurable": {
                "tenant_id": "default",
                "channel": "line",
                "source_type": "group",
                "target_id": "C1",
                "sender_id": "U1",
            }
        }
    )

    assert "Current members (3)" in text
    assert "U1" in text


@pytest.mark.asyncio
async def test_refresh_group_members_rejects_non_group_chat(monkeypatch) -> None:
    monkeypatch.setattr(
        "infrastructure.adapters.tools.line_members.tool.container",
        _StubContainer({}, []),
    )

    text = await refresh_group_members_impl(
        {
            "configurable": {
                "tenant_id": "default",
                "channel": "line",
                "source_type": "user",
                "target_id": "",
                "sender_id": "U1",
            }
        }
    )

    assert "not a group" in text.lower()
