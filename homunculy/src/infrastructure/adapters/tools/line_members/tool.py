"""Tool for refreshing LINE group members with cached fallback."""

from __future__ import annotations

from typing import Annotated

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from infrastructure.container import container

_GROUP = "group"
_ROOM = "room"


@tool
async def refresh_group_members(
    include_ids: bool = True,
    *,
    config: Annotated[RunnableConfig, "LangGraph runtime config"],
) -> str:
    """Refresh and list members of the current LINE group/room.

    Uses runtime chat context (`tenant_id`, `channel`, `source_type`, `target_id`,
    `sender_id`) from tool config. If LINE API can't return full list (e.g. 403),
    falls back to persisted participant registry.
    """
    return await refresh_group_members_impl(config, include_ids)


async def refresh_group_members_impl(
    config: RunnableConfig,
    include_ids: bool = True,
) -> str:
    cfg = dict(config.get("configurable", {}))

    tenant_id = _text(cfg, "tenant_id", "default")
    channel = _text(cfg, "channel", "line")
    source_type = _text(cfg, "source_type", _text(cfg, "line_source_type", ""))
    target_id = _text(cfg, "target_id", _text(cfg, "line_conversation_id", ""))
    sender_id = _text(cfg, "sender_id", _text(cfg, "user_id", ""))

    if channel != "line":
        return "This tool currently supports LINE chats only."

    if source_type not in {_GROUP, _ROOM}:
        return "This conversation is not a group chat."

    if not target_id:
        return "I couldn't identify the current group ID."

    channel_context = container.channel_context()
    participant_sync = container.participant_sync()

    # Trigger enrichment path (API first, then cache fallback)
    context = await channel_context.enrich_inbound(
        tenant_id=tenant_id,
        channel=channel,
        source_type=source_type,
        target_id=target_id,
        sender_id=sender_id or "unknown",
    )

    member_ids = context.get("line_conversation_member_ids")
    if not isinstance(member_ids, list) or not member_ids:
        member_ids = participant_sync.active_member_ids(target_id)

    if not member_ids:
        return (
            "I couldn't refresh a full member list right now. "
            "The LINE endpoint may be restricted for this account tier, "
            "and no cached members are available yet."
        )

    named = context.get("line_conversation_members")
    if isinstance(named, list) and named:
        labels = [_member_label(item, include_ids) for item in named]
        labels = [label for label in labels if label]
        if labels:
            return f"Current members ({len(member_ids)}): " + ", ".join(labels)

    if include_ids:
        return f"Current members ({len(member_ids)}): " + ", ".join(str(mid) for mid in member_ids)
    return f"Current members count: {len(member_ids)}"


def _member_label(item: object, include_ids: bool) -> str:
    if not isinstance(item, dict):
        return ""
    name = str(item.get("display_name") or "").strip()
    uid = str(item.get("user_id") or "").strip()
    if name and include_ids and uid:
        return f"{name} ({uid})"
    if name:
        return name
    return uid


def _text(mapping: dict, key: str, fallback: str) -> str:
    value = mapping.get(key)
    return value if isinstance(value, str) and value else fallback


# Backward-compatible alias for any internal call sites.
_refresh_group_members_impl = refresh_group_members_impl
